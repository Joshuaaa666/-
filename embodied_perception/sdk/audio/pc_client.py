import os
import json
import time
import threading
import tempfile
import asyncio
import base64
from typing import Optional
import wave
import sounddevice as sd
import numpy as np
import websockets


# 导入配置
try:
    import sys
    current_dir = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, current_dir)
    from config.config_loader import config
    CONFIG_AVAILABLE = True
except Exception as e:  # pylint: disable=broad-except
    print(f"配置加载失败: {e}")
    CONFIG_AVAILABLE = False

# 键盘支持
try:
    from pynput import keyboard
    from pynput.keyboard import Key
    KEYBOARD_AVAILABLE = True
except ImportError:
    print("Warning: pynput not available. Keyboard input disabled.")
    keyboard = None
    Key = None
    KEYBOARD_AVAILABLE = False


class AudioRecorder:
    """音频录制器"""
    def __init__(self, sample_rate=None, channels=None):
        # 从配置获取参数
        if CONFIG_AVAILABLE:
            recording_config = config.get_recording_config()
            self.sample_rate = sample_rate or recording_config['sample_rate']
            self.channels = channels or recording_config['channels']
        else:
            self.sample_rate = sample_rate or 16000
            self.channels = channels or 1
        self.audio_data = []
        self.stream = None
        self.is_recording = False

    def start_recording(self):
        if self.is_recording:
            return

        self.audio_data = []
        self.is_recording = True

        try:
            self.stream = sd.InputStream(
                samplerate=self.sample_rate,
                channels=self.channels,
                dtype='int16',
                callback=self._audio_callback
            )
            self.stream.start()
        except Exception as e:  # pylint: disable=broad-except
            print(f"录音启动失败: {e}")
            self.is_recording = False

    def stop_recording(self) -> Optional[str]:
        """停止录音并保存到临时文件"""
        if not self.is_recording:
            return None

        self.is_recording = False

        if self.stream:
            self.stream.stop()
            self.stream.close()
            self.stream = None

        if not self.audio_data:
            print("⚠️ 没有录制到音频数据")
            return None

        # 保存到临时文件
        try:
            # 创建临时文件
            temp_file = tempfile.NamedTemporaryFile(suffix='.wav', delete=False)
            temp_file.close()

            # 合并音频数据
            audio_array = np.concatenate(self.audio_data, axis=0)

            # 保存为WAV文件
            with wave.open(temp_file.name, 'wb') as wav_file:
                wav_file.setnchannels(self.channels)
                wav_file.setsampwidth(2)  # 16位 = 2字节
                wav_file.setframerate(self.sample_rate)
                wav_file.writeframes(audio_array.tobytes())

            return temp_file.name

        except Exception as e:  # pylint: disable=broad-except
            print(f"保存录音文件失败: {e}")
            return None

    def _audio_callback(self, indata, frames, time, status):
        """音频数据回调"""
        if status:
            print(f"录音状态: {status}")

        if self.is_recording:
            self.audio_data.append(indata.copy())


class PCClient:
    """PC客户端，通过平台WebSocket服务器与interact server通信"""

    def __init__(self):
        # 从配置文件获取平台参数
        if not CONFIG_AVAILABLE:
            raise RuntimeError("配置加载器不可用，无法启动客户端")

        platform_config = config.get_platform_config()
        self.platform_url = platform_config['server_url']
        self.api_key = platform_config['api_key']
        self.client_role = platform_config['client_role']
        self.client_role_id = platform_config['client_role_id']
        self.target_role = platform_config['server_role']
        self.target_role_id = None
        self.debug = bool(platform_config.get('debug', False))

        self.websocket = None
        self.is_connected = False
        self.is_running = True

        # 录音器
        self.recorder = AudioRecorder()
        self.is_recording = False

        # 键盘监听
        self.listener = None
        if KEYBOARD_AVAILABLE:
            self.listener = keyboard.Listener(
                on_press=self.on_key_press,
                on_release=self.on_key_release
            )

        # 消息ID计数器
        self.msg_id_counter = 0

        # 事件循环
        self.loop = None
        self.loop_thread = None

        # 用户和机器人信息 (模拟小程序的用户信息)
        self.robot_id = "robot_001"  # 可以通过配置或用户输入设置
        self.human_id = "pc_user_001"  # 可以通过配置或用户输入设置

    def get_robot_id_from_user(self) -> str:
        """从用户输入获取robot_id"""
        print("\n" + "=" * 60)
        print("🤖 需要获取机器人端的Robot ID")
        print("=" * 60)
        print("请按照以下步骤操作：")
        print("1. 查看机器人端的运行日志")
        print("2. 找到以下格式的日志信息：")
        print("   ✅ 自动获取robot_id: [某个ID]")
        print("3. 将该ID复制并粘贴到下面的输入框中")
        print("=" * 60)

        while True:
            try:
                robot_id = input("请输入Robot ID: ").strip()
                if robot_id:
                    print(f"✅ 已设置Robot ID为: {robot_id}")
                    return robot_id
                else:
                    print("❌ Robot ID不能为空，请重新输入")
            except KeyboardInterrupt:
                print("\n❌ 用户取消输入，程序退出")
                raise
            except EOFError:
                print("\n❌ 输入结束，程序退出")
                raise

    def get_next_msg_id(self) -> str:
        """获取下一个消息ID"""
        self.msg_id_counter += 1
        return f"client_msg_{self.msg_id_counter}"

    def on_key_press(self, key):
        """键盘按下事件"""
        try:
            if Key and key == Key.shift_r and not self.is_recording:
                print("\n[录音] Shift键按下，开始录音...")
                self.is_recording = True
                self.recorder.start_recording()

                # 发送中断信号
                if self.is_connected:
                    asyncio.run_coroutine_threadsafe(
                        self.send_interrupt(),
                        self.loop
                    )

        except Exception as e:  # pylint: disable=broad-except
            print(f"❌ 键盘按下事件错误: {e}")

    def on_key_release(self, key):
        """键盘释放事件"""
        try:
            if Key and key == Key.shift_r and self.is_recording:
                print("[录音] Shift键释放，停止录音...")
                self.is_recording = False

                # 停止录音并获取文件
                audio_file = self.recorder.stop_recording()

                if audio_file and self.is_connected:
                    # 发送音频文件
                    asyncio.run_coroutine_threadsafe(
                        self.send_audio_file(audio_file),
                        self.loop
                    )

        except Exception as e:  # pylint: disable=broad-except
            print(f"❌ 键盘释放事件错误: {e}")

    async def connect(self):
        """连接到平台WebSocket服务器"""
        try:
            print("正在连接到平台服务器")

            # 设置建连的HTTP头部参数
            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
                "Role": self.client_role,
                "Role-Id": self.client_role_id
            }

            self.websocket = await websockets.connect(
                self.platform_url,
                # additional_headers=headers
                extra_headers=headers
            )
            self.is_connected = True
            print("✅ 连接到平台服务器成功")
            print(f"🔗 目标服务器: {self.target_role} (ID: {self.target_role_id})")
            print(f"👤 当前用户信息: robot_id={self.robot_id}, human_id={self.human_id}")

            # 发送初始化消息
            await self.send_init()

            # 启动消息接收循环
            await self.message_loop()

        except Exception as e:  # pylint: disable=broad-except
            print(f"连接失败: {e}")
            self.is_connected = False

    async def disconnect(self):
        """断开连接"""
        self.is_connected = False
        if self.websocket:
            await self.websocket.close()
            print("🔗 连接已断开")

    async def send_platform_message(self, business_data: dict):
        """发送平台消息格式的消息"""
        if not self.is_connected or not self.websocket:
            print("❌ 未连接到平台服务器")
            return

        try:
            # 构造平台消息格式
            platform_message = {
                "msg_id": self.get_next_msg_id(),
                "reciever_role": self.target_role,
                "reciever_roleid": self.target_role_id,
                "data": business_data
            }

            message_str = json.dumps(platform_message, ensure_ascii=False)
            await self.websocket.send(message_str)

        except Exception as e:  # pylint: disable=broad-except
            print(f"发送消息失败: {e}")

    async def send_init(self):
        """发送初始化消息"""
        business_data = {
            "msg_type": "init",
            "msg_id": self.get_next_msg_id(),
            "content": {
                "robot_id": self.robot_id,
                "human_id": self.human_id
            }
        }
        await self.send_platform_message(business_data)
        print(f"📤 发送初始化消息: robot_id={self.robot_id}, human_id={self.human_id}")

    async def send_interrupt(self):
        """发送中断信号"""
        business_data = {
            "msg_type": "interrupt",
            "msg_id": self.get_next_msg_id(),
            "content": {
                "robot_id": self.robot_id,
                "human_id": self.human_id
            }
        }
        await self.send_platform_message(business_data)

    async def send_text(self, text: str):
        """发送文本消息"""
        business_data = {
            "msg_type": "human_interact_text",
            "msg_id": self.get_next_msg_id(),
            "content": {
                "robot_id": self.robot_id,
                "human_id": self.human_id,
                "text": text
            }
        }
        await self.send_platform_message(business_data)

    async def send_audio_file(self, audio_file_path: str):
        """发送音频文件"""
        try:
            # 读取音频文件并转为base64
            with open(audio_file_path, 'rb') as f:
                audio_data = f.read()

            audio_base64 = base64.b64encode(audio_data).decode('utf-8')

            business_data = {
                "msg_type": "human_interact_voice",
                "msg_id": self.get_next_msg_id(),
                "content": {
                    "robot_id": self.robot_id,
                    "human_id": self.human_id,
                    "audio_data": audio_base64
                }
            }

            await self.send_platform_message(business_data)

            # 删除临时文件
            os.unlink(audio_file_path)
            # print(f"🗑️ 已删除临时文件: {audio_file_path}")

        except Exception as e:  # pylint: disable=broad-except
            print(f"❌ 发送音频文件失败: {e}")

    async def send_action(self, action_type: str):
        """发送动作消息"""
        business_data = {
            "msg_type": "action",
            "msg_id": self.get_next_msg_id(),
            "content": {
                "robot_id": self.robot_id,
                "human_id": self.human_id,
                "action_type": action_type
            }
        }
        await self.send_platform_message(business_data)
        print(f"📤 发送动作消息: {action_type}")

    async def send_navigate(self, location_id: str):
        """发送导航消息"""
        business_data = {
            "msg_type": "navigate",
            "msg_id": self.get_next_msg_id(),
            "content": {
                "robot_id": self.robot_id,
                "human_id": self.human_id,
                "location_id": location_id
            }
        }
        await self.send_platform_message(business_data)
        print(f"📤 发送导航消息: {location_id}")

    async def send_switch_face_detection(self, turn_on: bool):
        """发送人脸识别开关消息"""
        business_data = {
            "msg_type": "switch_face_detection",
            "msg_id": self.get_next_msg_id(),
            "content": {
                "robot_id": self.robot_id,
                "human_id": self.human_id,
                "turn_on": turn_on
            }
        }
        await self.send_platform_message(business_data)
        print(f"📤 发送人脸识别开关: {'开启' if turn_on else '关闭'}")

    async def send_switch_searching(self, turn_on: bool):
        """发送找人开关消息"""
        business_data = {
            "msg_type": "switch_searching",
            "msg_id": self.get_next_msg_id(),
            "content": {
                "robot_id": self.robot_id,
                "human_id": self.human_id,
                "turn_on": turn_on
            }
        }
        await self.send_platform_message(business_data)
        print(f"📤 发送找人开关: {'开启' if turn_on else '关闭'}")

    async def send_switch_turn_and_vqa(self, turn_on: bool):
        """发送转身VQA开关消息"""
        business_data = {
            "msg_type": "switch_turn_and_vqa",
            "msg_id": self.get_next_msg_id(),
            "content": {
                "robot_id": self.robot_id,
                "human_id": self.human_id,
                "turn_on": turn_on
            }
        }
        await self.send_platform_message(business_data)
        print(f"📤 发送转身VQA开关: {'开启' if turn_on else '关闭'}")

    async def send_end(self):
        """发送结束消息"""
        business_data = {
            "msg_type": "end",
            "msg_id": self.get_next_msg_id(),
            "content": {
                "robot_id": self.robot_id,
                "human_id": self.human_id
            }
        }
        await self.send_platform_message(business_data)
        print("📤 发送结束消息")

    async def message_loop(self):
        """消息接收循环"""
        try:
            async for message in self.websocket:
                try:
                    if self.debug:
                        print("⬅️ [Debug] Received platform message:")
                        try:
                            print(json.dumps(json.loads(message), ensure_ascii=False, indent=2))
                        except Exception as e:  # pylint: disable=broad-except
                            print(f"❌ 错误: {e}")
                    data = json.loads(message)
                    await self.handle_platform_message(data)
                except json.JSONDecodeError as e:
                    print(f"❌ JSON解析错误: {e}")
                except Exception as e:  # pylint: disable=broad-except
                    print(f"❌ 处理消息错误: {e}")

        except websockets.exceptions.ConnectionClosed:
            print("🔗 平台服务器连接已断开")
            self.is_connected = False
        except Exception as e:  # pylint: disable=broad-except
            print(f"❌ 消息循环错误: {e}")
            self.is_connected = False

    async def handle_platform_message(self, data: dict):
        """处理平台消息"""
        if "send_result" in data:
            return

        # 处理业务消息 (来自 interact_server 的回复)
        business_data = data.get("data", {})
        if business_data:
            await self.handle_business_message(business_data)

    async def handle_business_message(self, data: dict):
        """处理业务消息 (来自 interact_server)"""
        msg_type = data.get("msg_type")
        code = data.get("code", 0)
        msg = data.get("msg", "")

        if msg_type == "init_reply":
            if code == 0:
                print("✅ 初始化成功")
            else:
                print(f"❌ 初始化失败: {msg}")
        elif msg_type in ["human_interact_voice_reply", "human_interact_text_reply", "interrupt_reply"]:
            if code == 0:
                print("✅ 消息处理成功")
            elif code == 1:
                print("⚠️ 消息处理被中断")
            else:
                print(f"❌ 消息处理失败: {msg}")
        elif msg_type in ["action_reply", "navigate_reply"]:
            if code == 0:
                print(f"✅ {msg_type} 处理成功")
            elif code == 1:
                print(f"⚠️ {msg_type} 处理被中断")
            else:
                print(f"❌ {msg_type} 处理失败: {msg}")
        elif msg_type in ["switch_face_detection_reply", "switch_searching_reply", "switch_turn_and_vqa_reply"]:
            turn_on = data.get("turn_on")
            if code == 0:
                status = "开启" if turn_on else "关闭"
                print(f"✅ 开关设置成功: {status}")
            elif code == 1:
                print(f"⚠️ 开关设置被中断")
            else:
                print(f"❌ 开关设置失败: {msg}")
        elif msg_type == "end_reply":
            if code == 0:
                print("✅ 结束处理成功")
            else:
                print(f"❌ 结束处理失败: {msg}")
        elif msg_type == "human_interact_text":
            # 处理服务器发来的文本消息 (如ASR结果广播)
            text = data.get("content", {}).get("text", "")
            print(f"📢 服务器广播: {text}")
        elif msg_type == "status_update":
            content = data.get("content", {})
            status = content.get("status", "unknown")
            can_interrupt = content.get("can_interrupt", False)
            # 仅在debug模式下显示状态更新
            if self.debug:
                interrupt_text = "可打断" if can_interrupt else "不可打断"
                print(f"📊 [状态] {status} ({interrupt_text})")
        elif msg_type == "error":
            print(f"❌ 服务器错误: {msg}")
        else:
            print(f"❓ 收到未知消息类型: {msg_type}")

    def start_keyboard_listener(self):
        """启动键盘监听"""
        if KEYBOARD_AVAILABLE and self.listener:
            self.listener.start()
            print("键盘监听已启动 (右Shift键录音)")
        else:
            print("键盘监听不可用")

    def stop_keyboard_listener(self):
        """停止键盘监听"""
        if self.listener and self.listener.running:
            self.listener.stop()
            print("🎹 键盘监听已停止")

    def start_terminal_interface(self):
        """启动终端输入界面"""
        def terminal_loop():
            print("\n📱 小程序协议测试客户端")
            print("=" * 50)
            print("基本功能:")
            print("• 输入文字按回车发送")
            print("• 按住右Shift键录音")
            print("• 输入'quit'退出")
            print("\n测试命令:")
            # print("• /action <类型>     - 发送动作消息")
            # print("• /nav <位置>        - 发送导航消息")
            # print("• /face on/off      - 人脸识别开关")
            # print("• /search on/off    - 找人开关")
            # print("• /vqa on/off       - 转身VQA开关")
            print("• /end              - 发送结束消息")
            print("• /info             - 显示当前用户信息")
            print("=" * 50)

            while self.is_running:
                try:
                    user_input = input("\n输入消息: ").strip()

                    if user_input.lower() in ['quit', 'exit', 'q']:
                        print("退出程序")
                        self.is_running = False
                        break

                    if not self.is_connected:
                        print("未连接到服务器，无法发送消息")
                        continue

                    if user_input.startswith('/'):
                        # 处理命令
                        asyncio.run_coroutine_threadsafe(
                            handle_command_async(user_input),
                            self.loop
                        )
                    elif user_input:
                        # 发送普通文本消息
                        asyncio.run_coroutine_threadsafe(
                            self.send_text(user_input),
                            self.loop
                        )

                except KeyboardInterrupt:
                    print("\n👋 用户中断，退出程序...")
                    self.is_running = False
                    break
                except EOFError:
                    print("\n👋 输入结束，退出程序...")
                    self.is_running = False
                    break
                except Exception as e:  # pylint: disable=broad-except
                    print(f"❌ 终端输入错误: {e}")

        async def handle_command_async(command):
            """异步处理命令"""
            parts = command[1:].split()
            if not parts:
                return

            cmd = parts[0].lower()

            if cmd == "action" and len(parts) > 1:
                action_type = " ".join(parts[1:])
                await self.send_action(action_type)
            elif cmd == "nav" and len(parts) > 1:
                location_id = " ".join(parts[1:])
                await self.send_navigate(location_id)
            elif cmd == "face" and len(parts) > 1:
                turn_on = parts[1].lower() == "on"
                await self.send_switch_face_detection(turn_on)
            elif cmd == "search" and len(parts) > 1:
                turn_on = parts[1].lower() == "on"
                await self.send_switch_searching(turn_on)
            elif cmd == "vqa" and len(parts) > 1:
                turn_on = parts[1].lower() == "on"
                await self.send_switch_turn_and_vqa(turn_on)
            elif cmd == "end":
                await self.send_end()
            elif cmd == "info":
                print(f"当前连接信息:")
                print(f"  robot_id: {self.robot_id}")
                print(f"  human_id: {self.human_id}")
                print(f"  目标服务器: {self.target_role}")
                print(f"  目标服务器ID: {self.target_role_id}")
                print(f"  连接状态: {'已连接' if self.is_connected else '未连接'}")
            else:
                print("❓ 未知命令，请参考帮助信息")

        # 在单独线程中运行终端界面
        terminal_thread = threading.Thread(target=terminal_loop, daemon=True)
        terminal_thread.start()
        return terminal_thread

    async def run_async(self):
        """异步运行客户端"""
        try:
            await self.connect()
        except Exception as e:  # pylint: disable=broad-except
            print(f"❌ 客户端运行错误: {e}")
        finally:
            await self.disconnect()

    def run(self):
        """运行客户端"""
        try:
            # 在启动前获取robot_id
            self.target_role_id = self.get_robot_id_from_user()
        except (KeyboardInterrupt, EOFError):
            print("程序退出")
            return

        # 创建事件循环
        self.loop = asyncio.new_event_loop()

        def run_loop():
            asyncio.set_event_loop(self.loop)
            self.loop.run_forever()

        self.loop_thread = threading.Thread(target=run_loop, daemon=True)
        self.loop_thread.start()

        # 启动键盘监听
        self.start_keyboard_listener()

        # 启动终端界面
        terminal_thread = self.start_terminal_interface()

        # 连接到平台服务器
        asyncio.run_coroutine_threadsafe(self.run_async(), self.loop)

        try:
            # 等待终端线程结束
            while self.is_running and terminal_thread.is_alive():
                time.sleep(0.1)
        except KeyboardInterrupt:
            print("\n👋 程序被中断")
        finally:
            self.cleanup()

    def cleanup(self):
        """清理资源"""
        print("🧹 清理资源...")
        self.is_running = False

        # 停止录音
        if self.is_recording:
            self.recorder.stop_recording()

        # 停止键盘监听
        self.stop_keyboard_listener()

        # 关闭事件循环
        if self.loop and self.loop.is_running():
            self.loop.call_soon_threadsafe(self.loop.stop)

        if self.loop_thread and self.loop_thread.is_alive():
            self.loop_thread.join(timeout=1.0)


if __name__ == "__main__":
    print("PC客户端启动中...")
    try:
        if CONFIG_AVAILABLE:
            config.print_config()
    except Exception as e:  # pylint: disable=broad-except
        print(f"配置错误: {e}")
        exit(1)

    # 创建并运行客户端
    client = PCClient()

    try:
        client.run()
    except Exception as e:  # pylint: disable=broad-except
        print(f"❌ 客户端运行错误: {e}")
    finally:
        client.cleanup()
