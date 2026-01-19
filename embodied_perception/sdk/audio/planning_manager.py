#!/usr/bin/env python3

# Copyright 2025 Tencent. All rights reserved.
import os
import json
import base64
import asyncio
import tempfile
import signal
import time
import argparse
from typing import Set, Optional
import threading
import logging
import websockets
import __main__
from audio_client import AudioClient
from audio_manager import AudioManager
from tts_streaming_manager import TTSStreamingManager
from planning_client import PlanningClient
from embodied_perception.common.utils.colored_logger import ColoredLogger
from embodied_perception.sdk.utils.config_loader import ConfigLoader
from embodied_perception.sdk.utils.socks5 import websocket_socks5_connect

from ptt_wechat_asr import (PTTWeChatASR, find_audio_device_id,
                            VIRTUAL_DEVICE_KEYWORDS, PHYSICAL_DEVICE_KEYWORDS,
                            find_evdev_device_path, DEFAULT_EVDEV_DEVICE_NAME)

try:
    from embodied_perception.sdk.ros.ros_bridge import RosBridge
    ROS_AVAILABLE = True
except ImportError as e:
    RosBridge = None
    ROS_AVAILABLE = False
    ROS_IMPORT_ERROR = str(e)

logger = ColoredLogger.get_logger(__name__)

try:
    import sys
    current_dir = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, current_dir)
    from config.config_loader import config
    CONFIG_AVAILABLE = True
except Exception as e:  # pylint: disable=broad-except
    logger.warning(f"配置加载失败: {e}")
    CONFIG_AVAILABLE = False


class PlanningManager:
    """Planning Manager，管理PlanningClient和TTSStreamingManager"""

    def __init__(self, use_g1_audio=None, use_api=None, test_mode=False, scene_name='guide_roboticsx_2025'):
        if not CONFIG_AVAILABLE:
            raise RuntimeError("Config loader not available, cannot start Planning Manager")

        platform_config = config.get_platform_config()
        audio_config = config.get_audio_config()
        self.robot_id = config.get_robot_id()

        self.test_mode = test_mode
        logger.info(f"🚀 启动{'测试' if self.test_mode else '正常'}模式")

        self.platform_url = platform_config['server_url']
        self.api_key = platform_config['api_key']
        self.server_role = platform_config['server_role']
        self.client_role = platform_config['client_role']

        self.websocket = None
        self.is_connected = False
        self.is_running = True

        self.use_g1_audio = (use_g1_audio if use_g1_audio is not None
                            else audio_config.get('use_g1_audio', False))
        self.use_api = use_api or audio_config['api']
        self.debug = bool(platform_config.get('debug', False))

        self.connected_clients: Set[str] = set()

        self.audio_client: Optional[AudioClient] = None
        self.audio_manager: Optional[AudioManager] = None
        self.tts_manager: Optional[TTSStreamingManager] = None

        self.last_instruction_id = ""
        self.interrupted_instruction_id = ""

        self._init_audio()
        self.reset_interrupt_state()

        self.planning_client: Optional[PlanningClient] = None
        client_config, _ = ConfigLoader.load(local_mode=False)
        robot_config = {
            'robot_id': self.robot_id,
            'scene_name': scene_name
        }
        self._init_planning_client(client_config, robot_config)

        # proxy
        self.proxy_url = None
        if client_config['socks5_proxy']:
            self.proxy_url = client_config['socks5_proxy']

        self.msg_id_counter = 0
        self.status_update_task: Optional[asyncio.Task] = None
        self.status_update_interval = 1.0
        self.heartbeat_task: Optional[asyncio.Task] = None
        self.heartbeat_interval = 60.0
        self.processing_tasks = {}

        self.loop = asyncio.new_event_loop()
        self.loop_thread = threading.Thread(target=self._run_event_loop, daemon=True, name="PlanningManagerLoop")
        self.loop_thread.start()

        # [PERF_METRIC] 5/6 flag
        self.first_llm_chunk_received = False
        self.ptt_listener: Optional[PTTWeChatASR] = None

    def _run_event_loop(self):

        asyncio.set_event_loop(self.loop)
        try:
            self.loop.run_forever()
        finally:
            self.loop.close()
            logger.info("Asyncio event loop stopped.")

    def _on_ptt_asr_result(self, text: str):
        if not text.strip():
            return
        logger.info(f"[PTT ASR Result] {text}")
        asyncio.run_coroutine_threadsafe(self.process_text_async(text), self.planning_client._loop)

    def _on_ptt_press(self):
        asyncio.run_coroutine_threadsafe(self.handle_interrupt(), self.planning_client._loop)

    def _init_ptt_listener(self, evdev_path: str, evdev_codes: str, device_id: Optional[int]):
        actual_device_id = device_id
        if actual_device_id is None:
            logger.info("No device ID provided, searching automatically...")
            keyword_priority_list = VIRTUAL_DEVICE_KEYWORDS + PHYSICAL_DEVICE_KEYWORDS
            actual_device_id = find_audio_device_id(keyword_priority_list)
            if actual_device_id is None:
                logger.error("PTT initialization failed: Could not find a suitable audio device.")
                raise RuntimeError("PTT audio device auto-detection failed.")

        try:
            self.ptt_listener = PTTWeChatASR(
                evdev_path=evdev_path,
                evdev_codes=evdev_codes,
                device_id=actual_device_id,
                result_callback=self._on_ptt_asr_result,
                ptt_press_callback=self._on_ptt_press,
            )
            self.ptt_listener.run()
            logger.info("PTT listener is running in the background.")
        except Exception as e:
            logger.error(f"Failed to initialize PTT listener: {e}")
            raise

    def _run_async(self):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(self.run_coroutine())
        finally:
            loop.close()

    def start_async(self):
        import threading
        self._thread = threading.Thread(target=self._run_async, daemon=True)
        self._thread.start()

    def stop(self):
        self.running = False
        if hasattr(self, '_thread') and self._thread.is_alive():
            self._thread.join(timeout=5)

    async def run_coroutine(self):
        try:
            server_task = asyncio.create_task(self.run_server())
            await server_task
        except asyncio.CancelledError:
            logger.error("\nReceived interrupt signal, shutting down Planning Manager")
        except Exception as e:  # pylint: disable=broad-except
            logger.error(f"Planning Manager runtime error: {e}")
        finally:
            self.cleanup()
            for task in asyncio.all_tasks():
                if task is not asyncio.current_task():
                    task.cancel()
            logger.info("Planning Manager closed")

    def _init_audio(self):
        try:
            self.audio_client = AudioClient()
            self.audio_manager = AudioManager(use_g1_audio=self.use_g1_audio)
            self.tts_manager = TTSStreamingManager(self.audio_client, self.audio_manager)
            logger.info("✅ 音频模块初始化完成")
        except Exception as e:  # pylint: disable=broad-except
            logger.error(f"❌ 音频模块初始化失败: {e}")
            self.audio_client = None
            self.audio_manager = None
            self.tts_manager = None

    def _init_planning_client(self, client_config: dict, robot_config: dict):
        try:
            def on_text_received(text: str, session_id: int, instruction_id: str = ""):
                logger.info(f"📝 [Planning] {text}")

                has_stream_complete = 'Stream_Complete' in text
                if has_stream_complete:
                    text = text.replace('Stream_Complete', '').strip()
                    if self.tts_manager:
                        self.tts_manager.mark_stream_complete(session_id)

                if text and self.tts_manager:
                    if self._is_old_conversation_text(instruction_id):
                        logger.info(f"🚫 [Planning] 忽略旧对话文本 (instruction_id: {instruction_id})")
                        return

                    if not text.strip():
                        logger.debug(f"🚫 [Planning] 跳过空文本")
                        return

                    # 若旧会话已完成，则自动开启新会话
                    if self.tts_manager.is_session_complete(session_id):
                        new_session_id = self.tts_manager.start_session()
                        if self.planning_client:
                            self.planning_client.set_current_session_id(new_session_id)
                        logger.info(f"🔀 [Planning] Stream_Complete 后自动切换新会话: {session_id} -> {new_session_id}")
                        session_id = new_session_id
                    else:
                        current_session = self.tts_manager.get_current_session_id()
                        if session_id != current_session:
                            logger.info(f"🔄 [Planning] Session不匹配，更新PlanningClient: {session_id} -> {current_session}")
                            if self.planning_client:
                                self.planning_client.set_current_session_id(current_session)
                            session_id = current_session
                    self.tts_manager.submit_sentence(text, session_id)

                    # 更新最后收到的instruction_id
                    if instruction_id:
                        self.last_instruction_id = instruction_id

            # 获取ROS节点参数
            ros_node = None
            if not self.test_mode:
                import __main__
                ros_node = getattr(__main__, 'ros_node_instance', None)

            self.planning_client = PlanningClient(
                client_config=client_config,
                robot_config=robot_config,
                text_callback=on_text_received,
                ros_node=ros_node,
                test_mode=self.test_mode
            )
            self.planning_client.start_async()

            status = self.planning_client.get_status_info()
            logger.info(f"✅ Planning客户端初始化完成")
            logger.info(f"   Robot ID: {status['robot_id']}")
            logger.info(f"   场景: {status['scene']}")
            logger.info(f"   模式: {'测试' if status['test_mode'] else ('ROS' if status['use_ros'] else '基础')}")

            if status['robot_id'] != self.robot_id:
                logger.warning(
                    f"⚠️ Robot ID不一致: PlanningManager({self.robot_id}) "
                    f"vs PlanningClient({status['robot_id']})"
                )

        except Exception as e:  # pylint: disable=broad-except
            logger.error(f"❌ Planning客户端初始化失败: {e}")
            self.planning_client = None

    def _is_old_conversation_text(self, instruction_id: str) -> bool:
        """
        检查是否为旧对话的文本
        """
        if not instruction_id or not self.interrupted_instruction_id:
            return False

        if instruction_id == self.interrupted_instruction_id:
            logger.debug(f"🚫 [Planning] 检测到旧对话文本 (instruction_id: {instruction_id})")
            return True

        if self.interrupted_instruction_id:
            logger.info(f"🔄 [Planning] 检测到新对话文本，清除打断标记 (old: {self.interrupted_instruction_id}, new: {instruction_id})")
            self.interrupted_instruction_id = ""

        return False

    def reset_interrupt_state(self):
        """重置打断状态，用于系统恢复或清理"""
        self.interrupted_instruction_id = ""
        self.last_instruction_id = ""
        logger.info("🔄 [Planning] 重置打断状态")

    def get_next_msg_id(self) -> str:
        """获取下一个消息ID"""
        self.msg_id_counter += 1
        return f"server_msg_{self.msg_id_counter}"

    def get_current_status(self) -> dict:
        is_playing = self.tts_manager and self.tts_manager.is_playing()
        status = {
            "status": "processing" if is_playing else "idle",
            "can_interrupt": is_playing
        }
        if not hasattr(self, '_last_status') or self._last_status != status['status']:
            logger.info(f"📊 状态: {status['status']}")
            self._last_status = status['status']
        return status

    def _debug_print_json(self, title: str, payload, max_lines: int = 20) -> None:
        """调试打印JSON，最多打印指定行数"""
        try:
            pretty = json.dumps(payload, ensure_ascii=False, indent=2)
        except Exception:  # pylint: disable=broad-except
            pretty = str(payload)
        lines = pretty.splitlines()
        if len(lines) > max_lines:
            truncated = "\n".join(lines[:max_lines])
            remaining = len(lines) - max_lines
            logger.info(title)
            logger.info(truncated)
            logger.info(f"... (truncated {remaining} lines)")
        else:
            logger.info(title)
            logger.info(pretty)

    async def send_status_update(self):
        """发送状态更新到所有连接的客户端"""
        if not self.connected_clients or not self.is_connected:
            return

        status_info = self.get_current_status()
        business_data = {
            "msg_type": "status_update",
            "msg_id": "server-push",
            "code": 0,
            "content": status_info
        }

        # 向所有连接的客户端发送状态更新
        for client_role_id in self.connected_clients.copy():
            try:
                await self.send_platform_message(client_role_id, business_data)
            except Exception as e:  # pylint: disable=broad-except
                logger.error(f"❌ Send status update to client {client_role_id} failed: {e}")
                # 从连接列表中移除失败的客户端
                self.connected_clients.discard(client_role_id)

    async def status_update_loop(self):
        """状态更新循环任务"""
        while self.is_running and self.is_connected:
            try:
                await self.send_status_update()
                await asyncio.sleep(self.status_update_interval)
            except asyncio.CancelledError:
                logger.info("📊 Status update task cancelled")
                break
            except Exception as e:  # pylint: disable=broad-except
                logger.error(f"❌ Status update loop error: {e}")
                await asyncio.sleep(self.status_update_interval)

    async def start_status_updates(self):
        """启动状态更新任务"""
        if self.status_update_task is None or self.status_update_task.done():
            self.status_update_task = asyncio.create_task(self.status_update_loop())
            logger.info("📊 Status update task started")

    async def stop_status_updates(self):
        """停止状态更新任务"""
        if self.status_update_task and not self.status_update_task.done():
            self.status_update_task.cancel()
            try:
                await self.status_update_task
            except asyncio.CancelledError:
                pass
            self.status_update_task = None
            logger.info("📊 Status update task stopped")

    async def send_heartbeat(self):
        """发送心跳消息"""
        if not self.is_connected or not self.websocket:
            return

        try:
            # 构造心跳消息
            heartbeat_message = {
                "msg_type": "heartbeat",
                "msg_id": self.get_next_msg_id()
            }

            message_str = json.dumps(heartbeat_message, ensure_ascii=False)
            await self.websocket.send(message_str)

        except Exception as e:  # pylint: disable=broad-except
            logger.error(f"❌ Send heartbeat failed: {e}")

    async def heartbeat_loop(self):
        """心跳循环任务"""
        while self.is_running and self.is_connected:
            try:
                await self.send_heartbeat()
                await asyncio.sleep(self.heartbeat_interval)
            except asyncio.CancelledError:
                logger.info("💓 Heartbeat task cancelled")
                break
            except Exception as e:  # pylint: disable=broad-except
                logger.error(f"❌ Heartbeat loop error: {e}")
                await asyncio.sleep(self.heartbeat_interval)

    async def start_heartbeat(self):
        """启动心跳任务"""
        if self.heartbeat_task is None or self.heartbeat_task.done():
            self.heartbeat_task = asyncio.create_task(self.heartbeat_loop())
            logger.info("💓 Heartbeat task started")

    async def stop_heartbeat(self):
        """停止心跳任务"""
        if self.heartbeat_task and not self.heartbeat_task.done():
            self.heartbeat_task.cancel()
            try:
                await self.heartbeat_task
            except asyncio.CancelledError:
                pass
            self.heartbeat_task = None
            logger.info("💓 Heartbeat task stopped")

    async def connect(self):
        """连接到平台WebSocket服务器"""
        try:
            # print("Connecting to platform server")

            # 设置建连的HTTP头部参数
            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
                "Role": self.server_role,
                "Role-Id": self.robot_id
            }

            self.websocket = await websocket_socks5_connect(
                self.platform_url,
                headers,
                self.proxy_url,
                ping_interval=5,
                ping_timeout=3,
            )
            self.is_connected = True
            logger.info("✅ 平台服务器连接成功")

            # 启动状态更新任务
            await self.start_status_updates()

            # 启动心跳任务
            await self.start_heartbeat()

            await self.message_loop()

        except Exception as e:  # pylint: disable=broad-except
            logger.error(f"Connection failed: {e}")
            self.is_connected = False

    async def disconnect(self):
        """断开连接"""
        self.is_connected = False

        # 停止状态更新任务
        await self.stop_status_updates()

        # 停止心跳任务
        await self.stop_heartbeat()

        if self.websocket:
            await self.websocket.close()
            logger.error("❌ Disconnected from platform server")

    async def send_platform_message(self, receiver_role_id: str, business_data: dict):
        """发送平台消息格式的消息到客户端"""
        if not self.is_connected or not self.websocket:
            logger.error("❌ Not connected to platform server")
            return

        try:
            # 构造平台消息格式
            platform_message = {
                "msg_type": "forward_message",
                "msg_id": self.get_next_msg_id(),
                "reciever_role": self.client_role,        # 发给 controller (PC客户端)
                "reciever_roleid": receiver_role_id,      # 具体的客户端 role_id
                "data": business_data                      # 原始业务数据
            }

            message_str = json.dumps(platform_message, ensure_ascii=False)
            if self.debug:
                self._debug_print_json("➡️ [Debug] Send to platform:",
                                     platform_message, max_lines=20)
            await self.websocket.send(message_str)

        except Exception as e:  # pylint: disable=broad-except
            logger.error(f"❌ Send platform message failed: {e}")

    async def send_reply_to_client(self, client_role_id: str, msg_type: str,
                                  msg_id: str, code: int, msg: str, extra_fields: dict = None):
        """发送回复消息到客户端"""
        business_data = {
            "msg_type": msg_type,
            "msg_id": msg_id,
            "code": code,
            "msg": msg
        }
        # 添加额外字段（如human_id, turn_on等）
        if extra_fields:
            business_data.update(extra_fields)
        await self.send_platform_message(client_role_id, business_data)

    async def send_error_reply_to_client(self, client_role_id: str, msg_id: str,
                                       error_code: str, error_msg: str):
        """发送错误回复到客户端"""
        business_data = {
            "msg_type": "error",
            "msg_id": msg_id,
            "code": -1,
            "msg": f"{error_code}: {error_msg}"
        }
        await self.send_platform_message(client_role_id, business_data)

    async def broadcast_text_message(self, text: str):
        """向所有连接的客户端广播文本消息"""
        if not self.connected_clients:
            return

        business_data = {
            "msg_type": "human_interact_text",
            "msg_id": self.get_next_msg_id(),
            "content": {
                "text": text
            }
        }

        # 向所有连接的客户端发送消息
        for client_role_id in self.connected_clients.copy():
            try:
                await self.send_platform_message(client_role_id, business_data)
            except Exception as e:  # pylint: disable=broad-except
                logger.error(f"❌ Broadcast message to client {client_role_id} failed: {e}")
                self.connected_clients.discard(client_role_id)

    async def message_loop(self):
        """消息接收循环"""
        while self.is_running and self.is_connected:
            try:
                message = await asyncio.wait_for(self.websocket.recv(), timeout=1.0)
                try:
                    data = json.loads(message)
                    if self.debug:
                        self._debug_print_json("⬅️ [Debug] Received platform message:",
                                             data, max_lines=20)
                    await self.handle_platform_message(data)
                except json.JSONDecodeError as e:
                    logger.error(f"❌ JSON decode error: {e}")
                except Exception as e:  # pylint: disable=broad-except
                    logger.error(f"❌ Process message error: {e}")
            except asyncio.TimeoutError:
                if not self.is_running or not self.is_connected:
                    break
                continue
            except websockets.exceptions.ConnectionClosed:
                logger.info("🔗 Platform server connection closed")
                self.is_connected = False
            except Exception as e:  # pylint: disable=broad-except
                logger.error(f"❌ Message loop error: {e}")
                self.is_connected = False

    async def handle_platform_message(self, data: dict):
        """处理平台消息"""
        # 检查是否是发送确认消息
        if "send_result" in data:
            # 平台确认消息，不输出日志
            return

        # 处理业务消息 (来自客户端)
        sender_role = data.get("sender_role")
        sender_role_id = data.get("sender_roleid", "")
        business_data = data.get("data", {})

        if sender_role == self.client_role and business_data:
            # 记录客户端连接
            if sender_role_id and sender_role_id not in self.connected_clients:
                self.connected_clients.add(sender_role_id)
                logger.info(f"✅ Client connected: {sender_role_id[:8]}..., "
                f"total connections: {len(self.connected_clients)}")

            await self.process_business_message(sender_role_id, business_data)

    async def process_business_message(self, client_role_id: str, data: dict):
        """处理具体业务消息"""
        msg_type = data.get("msg_type")
        msg_id = data.get("msg_id", "")
        content = data.get("content", {})

        if msg_type == 'human_interact_voice':
            logger.info(f"🎤 收到语音消息")
        elif msg_type == 'human_interact_text':
            logger.info(f"💬 收到文本消息")
        elif msg_type == 'interrupt':
            logger.info(f"🚫 收到中断信号")
        elif msg_type not in ['init', 'end']:
            logger.info(f"📨 收到消息: {msg_type}")

        # 消息分发
        if msg_type == "init":
            await self.handle_init(client_role_id, msg_id, content)
        elif msg_type == "interrupt":
            await self.handle_interrupt(client_role_id, msg_id, content)
        elif msg_type == "human_interact_voice":
            await self.handle_voice_message(client_role_id, msg_id, content)
        elif msg_type == "human_interact_text":
            await self.handle_text_message(client_role_id, msg_id, content)
        elif msg_type == "action":
            await self.handle_action(client_role_id, msg_id, content)
        # elif msg_type == "navigate":
        #     await self.handle_navigate(client_role_id, msg_id, content)
        elif msg_type == "status_update_reply":
            await self.handle_status_update_reply(client_role_id, msg_id, content)
        elif msg_type == "end":
            await self.handle_end(client_role_id, msg_id, content)
        else:
            await self.handle_unknown(client_role_id, msg_id, msg_type)

    async def handle_init(self, client_role_id: str, msg_id: str, content: dict):
        """处理初始化消息"""
        # robot_id = content.get('robot_id')
        human_id = content.get('human_id')

        if client_role_id in self.processing_tasks:
            self.processing_tasks[client_role_id].cancel()

        async def process_and_reply():
            try:
                await self.send_reply_to_client(
                    client_role_id,
                    "init_reply",
                    msg_id,
                    0,
                    "success",
                    {"human_id": human_id}
                )
            except asyncio.CancelledError:
                await self.send_reply_to_client(
                    client_role_id,
                    "init_reply",
                    msg_id,
                    1,
                    "interrupted",
                    {"human_id": human_id}
                )

        task = asyncio.create_task(process_and_reply())
        self.processing_tasks[client_role_id] = task

    async def handle_interrupt(self, client_role_id: Optional[str] = None,
                                msg_id: Optional[str] = None,
                                content: Optional[dict] = None):
        """Handle interrupt signal"""

        # 记录打断时的instruction_id，用于后续过滤旧对话文本
        if self.last_instruction_id:
            self.interrupted_instruction_id = self.last_instruction_id
            logger.info(f"🚫 [Planning] 记录打断时的instruction_id: {self.interrupted_instruction_id}")

        # 停止 TTS（会停止所有合成和播放任务）
        if self.tts_manager:
            await self.tts_manager.stop_async()

        # 清空planning_client的action队列
        if self.planning_client:
            self.planning_client._clear_action_queue()
            logger.info("🚫 [Planning] 已清空action队列")

        # Send reply and cancel task
        if client_role_id:
            human_id = content.get('human_id') if content else ''

            if client_role_id in self.processing_tasks:
                self.processing_tasks[client_role_id].cancel()
                del self.processing_tasks[client_role_id]

            await self.send_reply_to_client(
                client_role_id,
                "interrupt_reply",
                msg_id,
                0,
                "success",
                {"human_id": human_id}
            )

    async def handle_voice_message(self, client_role_id: str, msg_id: str, content: dict):
        """Handle voice message"""
        human_id = content.get('human_id')
        audio_data_b64 = content.get("audio_data", "")

        if not audio_data_b64:
            await self.send_error_reply_to_client(client_role_id, msg_id, "no_audio_data", "Missing audio data")
            return

        if client_role_id in self.processing_tasks:
            self.processing_tasks[client_role_id].cancel()

        async def process_and_reply():
            try:
                # Decode base64 audio data
                audio_data = base64.b64decode(audio_data_b64)

                # Save to temporary file
                temp_file = tempfile.NamedTemporaryFile(suffix='.wav', delete=False)
                temp_file.write(audio_data)
                temp_file.close()

                await self.send_reply_to_client(
                    client_role_id,
                    "human_interact_voice_reply",
                    msg_id,
                    0,
                    "success",
                    {"human_id": human_id}
                )

            # Process ASR and TTS asynchronously
                asyncio.create_task(self.process_voice_async(temp_file.name))

            except asyncio.CancelledError:
                await self.send_reply_to_client(
                    client_role_id,
                    "human_interact_voice_reply",
                    msg_id,
                    1,
                    "interrupted",
                    {"human_id": human_id}
                )

        task = asyncio.create_task(process_and_reply())
        self.processing_tasks[client_role_id] = task

    async def handle_text_message(self, client_role_id: str, msg_id: str, content: dict):
        """Handle text message"""
        human_id = content.get('human_id')
        text = content.get("text", "")

        if not text.strip():
            await self.send_error_reply_to_client(client_role_id, msg_id, "empty_text", "Empty text content")
            return

        if client_role_id in self.processing_tasks:
            self.processing_tasks[client_role_id].cancel()

        async def process_and_reply():
            try:
                await self.send_reply_to_client(
                    client_role_id,
                    "human_interact_text_reply",
                    msg_id,
                    0,
                    "success",
                    {"human_id": human_id}
                )

                asyncio.create_task(self.process_text_async(text))

            except asyncio.CancelledError:
                await self.send_reply_to_client(
                    client_role_id,
                    "human_interact_text_reply",
                    msg_id,
                    1,
                    "interrupted",
                    {"human_id": human_id}
                )

        task = asyncio.create_task(process_and_reply())
        self.processing_tasks[client_role_id] = task


    async def handle_status_update_reply(self, client_role_id: str, msg_id: str, content: dict):
        pass

    async def handle_action(self, client_role_id: str, msg_id: str, content: dict):
        """处理动作选项消息"""
        robot_id = content.get('robot_id')
        human_id = content.get('human_id')
        action_type = content.get('action_type')

        logger.info(f"[Action] Processing action: {action_type} for robot_id: {robot_id}, human_id: {human_id}")

        if client_role_id in self.processing_tasks:
            self.processing_tasks[client_role_id].cancel()

        async def process_and_reply():
            try:
                await self.send_reply_to_client(
                    client_role_id,
                    "action_reply",
                    msg_id,
                    0,
                    "success",
                    {"human_id": human_id}
                )

                if action_type in ['refresh', 'reset']:
                    logger.info(f"🔄 [Action] Processing refresh or reset")
                    asyncio.create_task(self.process_text_async('refresh'))
            except asyncio.CancelledError:
                await self.send_reply_to_client(
                    client_role_id,
                    "action_reply",
                    msg_id,
                    1,
                    "interrupted",
                    {"human_id": human_id}
                )

        task = asyncio.create_task(process_and_reply())
        self.processing_tasks[client_role_id] = task

    async def handle_end(self, client_role_id: str, msg_id: str, content: dict):
        """处理结束消息"""
        robot_id = content.get('robot_id')
        human_id = content.get('human_id')

        logger.info(f"🔚 [End] Processing end message for robot_id: {robot_id}, human_id: {human_id}")

        if client_role_id in self.processing_tasks:
            self.processing_tasks[client_role_id].cancel()
            del self.processing_tasks[client_role_id]

        if client_role_id in self.connected_clients:
            self.connected_clients.discard(client_role_id)
            logger.info(f"📤 Client disconnected: {client_role_id[:8]}..., "
            f"total connections: {len(self.connected_clients)}")

        async def process_and_reply():
            try:
                await self.send_reply_to_client(
                    client_role_id,
                    "end_reply",
                    msg_id,
                    0,
                    "success",
                    {"human_id": human_id}
                )
            except asyncio.CancelledError:
                await self.send_reply_to_client(
                    client_role_id,
                    "end_reply",
                    msg_id,
                    1,
                    "interrupted",
                    {"human_id": human_id}
                )

        task = asyncio.create_task(process_and_reply())
        self.processing_tasks[client_role_id] = task

    async def handle_unknown(self, client_role_id: str, msg_id: str, msg_type: str):
        """处理未知消息类型"""
        logger.error(f"❓ [Unknown] Received unknown message type: {msg_type}")

        business_data = {
            "msg_type": "error_reply",
            "msg_id": msg_id,
            "code": -1,
            "msg": f"未知消息类型/Unknown message type: {msg_type}"
        }
        await self.send_platform_message(client_role_id, business_data)

    async def process_voice_async(self, audio_file_path: str):
        """异步处理语音：ASR + TTS（临时架构）"""
        try:
            if not self.audio_client or not self.tts_manager:
                logger.error("❌ 音频模块未初始化")
                return

            loop = asyncio.get_running_loop()
            asr_result = await loop.run_in_executor(
                None, self.audio_client.asr_infer, audio_file_path
            )

            try:
                os.unlink(audio_file_path)
            except Exception as e:  # pylint: disable=broad-except
                logger.warning(f"删除临时文件失败: {e}")

            if asr_result.strip():
                if self.planning_client:
                    session_id = self.tts_manager.start_session()
                    self.planning_client.set_current_session_id(session_id)
                    self.planning_client.enqueue_user_input(asr_result)
                else:
                    logger.error("❌ Planning客户端未初始化")

            else:
                logger.info("⚠️ ASR识别为空")
                self.tts_manager.submit_sentences_batch(["抱歉", "我没有听清楚你说的内容", "请再说一遍。"])

        except Exception as e:  # pylint: disable=broad-except
            logger.error(f"❌ 语音处理失败: {e}")

    async def process_text_async(self, text: str):
        """异步处理文本：直接 TTS（临时架构）"""
        try:
            if not self.tts_manager:
                logger.error("❌ 音频模块未初始化")
                return

            if self.planning_client:
                session_id = self.tts_manager.start_session()
                self.planning_client.set_current_session_id(session_id)
                self.planning_client.enqueue_user_input(text)
            else:
                logger.error("❌ Planning客户端未初始化")

        except Exception as e:  # pylint: disable=broad-except
            logger.error(f"❌ 文本处理失败: {e}")

    async def run_server(self):
        """运行Planning Manager（含自动重连）"""
        retry_interval_seconds = 1.0
        while self.is_running:
            try:
                await self.connect()
                if self.is_running:
                    logger.info("🔁 Connection to platform closed, preparing to reconnect")
                await self.disconnect()
            except asyncio.CancelledError:
                logger.info("🛑 Planning Manager run task cancelled")
                break
            except Exception as e:  # pylint: disable=broad-except
                logger.error(f"❌ Planning Manager runtime error: {e}")

            if not self.is_running:
                break

            logger.info(f"⏳ Reconnecting to platform in {int(retry_interval_seconds)}s ...")
            try:
                await asyncio.sleep(retry_interval_seconds)
            except asyncio.CancelledError:
                logger.info("🛑 Reconnect sleep cancelled")
                break

        try:
            await self.disconnect()
        except Exception:  # pylint: disable=broad-except
            pass

    def cleanup(self):
        logger.info("🧹 清理Planning Manager资源")
        self.is_running = False

        for task in self.processing_tasks.values():
            if not task.done():
                task.cancel()
        self.processing_tasks.clear()

        if self.tts_manager:
            self.tts_manager.cleanup()
            self.tts_manager = None

        if self.audio_client:
            self.audio_client.cleanup()
            self.audio_client = None

        if self.audio_manager:
            self.audio_manager.cleanup()
            self.audio_manager = None

        if self.planning_client:
            self.planning_client.stop()
            self.planning_client = None

        if self.ptt_listener:
            self.ptt_listener.stop()
            self.ptt_listener = None

        self.connected_clients.clear()
        self.status_update_task = None
        self.heartbeat_task = None

        # Stop the event loop
        if self.loop and self.loop.is_running():
            for task in asyncio.all_tasks(loop=self.loop):
                try:
                    task.cancel()
                except Exception as e:  # pylint: disable=broad-except
                    logger.warning(f"取消任务时出错: {e}")
            self.loop.call_soon_threadsafe(self.loop.stop)

        if self.loop_thread and self.loop_thread.is_alive():
            self.loop_thread.join(timeout=2.0)
            if self.loop_thread.is_alive():
                logger.warning("loop thread 没有停止")


def main():
    """主函数"""
    parser = argparse.ArgumentParser(description='Planning Manager')
    parser.add_argument('--test', action='store_true',
                       help='PC测试模式（无ROS依赖）')
    parser.add_argument('--scene', type=str, default='guide_roboticsx_2025',
                       help='场景名称 (默认: guide_roboticsx_2025)')
    parser.add_argument('--input-mode', type=str, default='mini_program',
                        choices=['mini_program', 'bluetooth'],
                        help="Input mode: 'mini_program' (default) or 'bluetooth'")
    parser.add_argument('--list-devices', action='store_true',
                        help='List all available audio devices and exit')
    try:
        import rospy  # pylint: disable=import-error
        argv = rospy.myargv(argv=None)
        args = parser.parse_args(argv[1:])
    except Exception:  # pylint: disable=broad-except
        import sys
        filtered_argv = [arg for arg in sys.argv[1:] if not arg.startswith('__')]
        args = parser.parse_args(filtered_argv)

    if args.list_devices:
        import sounddevice as sd
        print("\n" + "="*60 + "\nAvailable Audio Devices:\n" + "="*60)
        for i, dev in enumerate(sd.query_devices()):
            in_ch = dev.get('max_input_channels', 0)
            out_ch = dev.get('max_output_channels', 0)
            print(f"[{i:2d}] {dev['name']}\n    Input:{in_ch}ch, \
                  Output:{out_ch}ch, SampleRate:{dev['default_samplerate']:.0f}Hz")
        print("\n" + "="*60)
        return

    # 根据运行模式重新初始化logger
    if args.test:
        test_mode = True
        test_log_dir = os.path.expanduser('~/Desktop/data/roboticsx/log')
        os.makedirs(test_log_dir, exist_ok=True)
        localtime = time.localtime()
        suffix = time.strftime("%Y-%m-%d_%H-%M-%S", localtime).strip()
        test_log_path = f'{test_log_dir}/embodied_perception-{suffix}.log'

        # 重新初始化logger用于测试模式
        ColoredLogger._initialized = False
        ColoredLogger(log_path=test_log_path)
        logger = ColoredLogger.get_logger(__name__)
        logging.getLogger().setLevel(logging.INFO)
        logger.info("🧪 启用测试模式")
    else:
        test_mode = False
        logger = ColoredLogger.get_logger(__name__)
        logger.info("🚀 启用真机模式")

    logger.info("Starting Planning Manager...")

    if not CONFIG_AVAILABLE:
        logger.error("❌ 配置加载失败，无法启动Planning Manager")
        return

    config.print_config()

    server = None
    try:
        if test_mode:
            server = PlanningManager(test_mode=test_mode, scene_name=args.scene)

            if args.input_mode == 'bluetooth':
                evdev_path = find_evdev_device_path(DEFAULT_EVDEV_DEVICE_NAME)
                if not evdev_path:
                    logger.error("无法自动检测到evdev设备路径，请确保蓝牙对讲机PTT设备已连接。")
                    return
                server._init_ptt_listener(
                    evdev_path=evdev_path,
                    evdev_codes='208,168',
                    device_id=None
                )
                logger.info("蓝牙对讲机PTT模式配置完成，等待按键事件。")
            server.start_async()

            try:
                def signal_handler(signum, frame):
                    logger.info("\nReceived interrupt signal, shutting down Planning Manager...")
                    if server:
                        server.cleanup()
                    exit(0)

                signal.signal(signal.SIGINT, signal_handler)
                signal.signal(signal.SIGTERM, signal_handler)

                logger.info("Planning Manager is running, press Ctrl+C to stop...")
                print("Planning Manager is running, press Ctrl+C to stop...")
                while True:
                    time.sleep(1)

            except KeyboardInterrupt:
                logger.info("\nReceived interrupt signal, shutting down Planning Manager...")
                if server:
                    server.cleanup()

        else:
            try:
                # 检查ROS是否可用
                if not ROS_AVAILABLE:
                    raise ImportError(f"ROS模块不可用: {ROS_IMPORT_ERROR}")

                ros_node = RosBridge.init_node('planning', disable_signals=False)
                stop_handler = RosBridge.create_stop_handler()

                # rospy会覆盖默认logger，重新初始化
                ColoredLogger._initialized = False
                ColoredLogger()
                logger = ColoredLogger.get_logger(__name__)

                if RosBridge.is_ros2():
                    logger.info("🚀 ROS2节点初始化完成: planning")
                else:
                    logger.info("🚀 ROS1节点初始化完成: planning")

                __main__.ros_node_instance = ros_node

                # In ROS mode, parameters are from ROS parameter server
                scene_name = None
                input_mode = None
                try:
                    import rospy
                    scene_name = rospy.get_param('~scene_name', 'guide_roboticsx_2025')
                    input_mode = rospy.get_param('~input_mode', 'mini_program')
                except Exception as e:  # pylint: disable=broad-except
                    scene_name = 'guide_roboticsx_2025'
                    input_mode = 'mini_program'
                    logger.warning(f"⚠️ 无法从ROS获取scene_name: {e}，使用默认值: {scene_name}")

                server = PlanningManager(test_mode=test_mode, scene_name=scene_name)

                if input_mode == 'bluetooth':
                    evdev_path = find_evdev_device_path(DEFAULT_EVDEV_DEVICE_NAME)
                    if not evdev_path:
                        logger.error("无法自动检测到evdev设备路径，请确保蓝牙对讲机PTT设备已连接。")
                        return
                    server._init_ptt_listener(
                        evdev_path=evdev_path,
                        evdev_codes='208,168',
                        device_id=None
                    )
                    logger.info("蓝牙PTT模式配置完成，等待按键事件。")

                server.start_async()

                while not RosBridge.should_exit(stop_handler):
                    RosBridge.spin_once(ros_node, timeout_sec=0.1)

                RosBridge.shutdown(ros_node, "Planning Manager shutdown")

            except Exception as e:  # pylint: disable=broad-except
                logger.error(f"❌ ROS节点初始化失败: {e}")
                return
    finally:
        if server:
            server.cleanup()


if __name__ == "__main__":
    main()
