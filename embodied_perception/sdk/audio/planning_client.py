import uuid
import json
import traceback
import base64
import random
from datetime import datetime
import asyncio
import websockets
from embodied_perception.common.utils.colored_logger import ColoredLogger
from embodied_perception.sdk.utils.socks5 import websocket_socks5_connect

# 条件导入ROS相关模块
try:
    import cv2
    from cv_bridge import CvBridge
    from embodied_perception.sdk.ros.ros_bridge import RosBridge
    from embodied_perception.sdk.ros.ros_messages import RosMessages
    ROS_AVAILABLE = True
except ImportError as e:
    ROS_AVAILABLE = False
    ROS_IMPORT_ERROR = e


class ErrorCode:
    SUCCESS = 0
    UNKNOWN_MESSAGE_TYPE = -1
    CLIENT_NOT_INITIALIZED = 1


class PlanningClient:
    """
    Planning WebSocket 客户端 - 基于原始websocket_client.py适配
    用于连接云端 Planning 服务，发送用户输入并接收流式文本响应
    """
    def __init__(self, client_config: dict, robot_config: dict,
                 text_callback, query_state_callback=None, ros_node=None, test_mode=False):

        self.cloud_planning_url = client_config.get('cloud_planning_url', '')
        if client_config.get('local_mode', False):
            self.cloud_planning_url = client_config.get('local_planning_url', '')
        self.cloud_algo_token = "Bearer " + client_config.get('cloud_algo_token', '')
        self.robot_id = robot_config.get('robot_id', 'default_robot')
        self.planning_scene = robot_config.get('scene_name', 'default_scene')

        self.test_mode = test_mode
        self.ros_node = ros_node
        self.logger = ColoredLogger.get_logger(__name__)

        if self.test_mode:
            self.use_ros = False
            self.logger.info("🧪 测试模式：禁用ROS功能")
        else:
            if not ROS_AVAILABLE:
                raise ImportError(f"非测试模式下必须有ROS环境，但导入失败: {ROS_IMPORT_ERROR}")

            self.use_ros = True
            self.logger.info(f"🔗 非测试模式：启用ROS功能")

        if self.robot_id == "" or self.robot_id == "default_robot":
            try:
                from embodied_perception.sdk.audio_v2.config.config_loader import config
                self.robot_id = config.get_robot_id()
                self.logger.info(f"📋 从ConfigLoader获取robot_id: {self.robot_id}")
            except Exception as e:  # pylint: disable=broad-except
                self.logger.warning(f"⚠️ 从ConfigLoader获取robot_id失败: {e}，使用默认值")
                self.robot_id = "default_robot"

        self.text_callback = text_callback
        self._query_state_for_planning = query_state_callback

        self.last_action = None
        self.websocket = None
        self.running = False
        self._loop = None
        self.logger = ColoredLogger.get_logger(__name__)

        self.current_session_id = 0

        self.latest_color_img = None
        self.bridge = None
        self.planning_human_interact_pub = None
        self.planning_actions_pub = None

        self.test_action_feedback_tasks = {}

        self.action_queue = []
        self.action_queue_task = None
        self.action_send_interval = 3.0

        # proxy
        self.proxy_url = None
        if client_config['socks5_proxy']:
            self.proxy_url = client_config['socks5_proxy']

    async def connect(self):
        try:
            extra_headers = {
                "Content-Type": "application/json",
                'Robot-Id': self.robot_id,
                'Authorization': self.cloud_algo_token,
                'Module': 'planning_sandbox'
                # 'Module': 'planning_dev'
            }

            self.websocket = await websocket_socks5_connect(
                uri=self.cloud_planning_url,
                extra_headers=extra_headers,
                ping_interval=10,
                ping_timeout=10,
                max_size=10 * 1024 * 1024,
                proxy_url=self.proxy_url
            )
            self.logger.info(f"Connected to plan model server: {self.cloud_planning_url}")
            return True
        except Exception as e:  # pylint: disable=broad-except
            self.logger.error(f"Failed to connect to server: {e}")
            return False

    async def initialize(self):
        if not self.websocket:
            self.logger.error("Failed to send init message to planning server, websocket is not connected")
            return False

        init_message = {
            "msg_type": "init",
            "msg_id": str(uuid.uuid4()),
            "content": {
                "scene": self.planning_scene,
                "robot_desc": {
                        "function": {
                            "type": "function",
                            "name": "Done",
                            "description": "Signal completion of action sequence. This is a no-operation action that "
                                           "indicates the agent has completed its current task or action sequence. It "
                                           "always succeeds and can be used as a termination signal.",
                            "parameters": {
                                "type": "object",
                                "properties": {}
                            }
                        }
                    },
                "vla_desc": "xx",
                "preference": "xx",
            }
        }

        await self.websocket.send(json.dumps(init_message))
        self.logger.info(f"Successfully sent init message to planning server. Robot id: {self.robot_id}")
        return True

    async def handle_messages(self):
        if not self.websocket:
            self.logger.error("Failed to handle messages from planning server, websocket is not connected")
            return

        while self.running:
            try:
                # Add timeout to break recv() blocking
                message = await asyncio.wait_for(self.websocket.recv(), timeout=0.5)
                message = json.loads(message)
                message_msg_type = message.get("msg_type")

                # 根据消息类型分发处理
                await self._dispatch_message(message, message_msg_type)
            except asyncio.TimeoutError:
                # Check running status periodically
                if not self.running:
                    break
                continue
            except websockets.exceptions.ConnectionClosed:
                self.logger.error("Connection closed in handle_messages")
                raise
            except Exception as e:  # pylint: disable=broad-except
                self.logger.error(f"Failed to handle messages: {e}, traceback: {traceback.format_exc()}")
                raise

    async def _dispatch_message(self, message, msg_type):
        """根据消息类型分发到对应的处理方法"""
        if msg_type == "get_env":
            await self._handle_get_env_message(message)
        elif msg_type == "human_interact":
            await self._handle_human_interact_message(message)
        elif msg_type == "actions":
            await self._handle_actions_message(message)
        elif msg_type == "heartbeat":
            self.logger.info(f"Received message heartbeat: {message}")
        elif msg_type == "end":
            self.logger.info(f"Received message end: {message}")
        elif 'reply' not in msg_type:
            self.logger.info(f"Received unknown message: {message}")

    async def _handle_get_env_message(self, message):
        """处理get_env消息"""
        await self.handle_get_env(message)
        self.logger.info(f"Received message get_env: {message}")

    async def _handle_human_interact_message(self, message):
        """处理human_interact消息"""
        content = message.get("content", {})
        text = content.get("text", "")
        human_id = content.get("human_id", "")
        instruction_id = content.get("instruction_id", "")

        # 提交tts任务
        # TODO(henrychi)：后续tts调用逻辑迁移到云上规划框架，这部分可以直接删除
        if text and self.text_callback:
            try:
                if human_id is not None and 'SYSTEM_' in human_id:
                    pass  # 系统消息，不进行TTS
                else:
                    self.text_callback(text, self.current_session_id, instruction_id)
            except Exception as e:  # pylint: disable=broad-except
                self.logger.error(f"Text callback failed: {e}")

    async def _handle_actions_message(self, message):
        """处理actions消息"""
        self.logger.info(f"Received message actions: {message}")
        actions_list = message["content"]["actions"]

        if len(actions_list) > 0:
            self.last_action = actions_list[-1]

        # 立即发送navigate类型的actions
        navigate_actions = [action for action in actions_list if self._is_navigate_action(action)]
        if navigate_actions:
            await self._send_actions_immediately(navigate_actions)

        # 将非navigate actions添加到队列（按时间间隔发送）
        non_navigate_actions = [action for action in actions_list if not self._is_navigate_action(action)]
        if non_navigate_actions:
            self._add_actions_to_queue(non_navigate_actions)

        # 测试模式下，模拟action feedback
        if self.test_mode:
            await self._simulate_action_feedback(actions_list)

    async def handle_get_env(self, data):
        try:
            graph_str = ''
            bddl = ''
            rgb_base64str = ''

            if self._query_state_for_planning:
                graph_str, bddl, rgb_base64str = self._query_state_for_planning()
            elif self.use_ros and self.latest_color_img is not None:
                r = cv2.imencode('.jpg', self.latest_color_img)[1]
                rgb_base64str = base64.b64encode(r).decode('utf-8')
                self.logger.info("Color image received")
            else:
                self.logger.warning("No available image data")

            state_dict = {
                'BDDL': bddl,
                'Agent_State': '',
                'Current_Frame': rgb_base64str,
                'Graph': graph_str,
            }
        except asyncio.exceptions.TimeoutError:
            self.logger.warning(f"Timeout in handle_get_env while waiting for state queue")
            return
        content = {
            "timestamp": self.get_timestamp(),
            "bddl": state_dict['BDDL'],
            "graph": state_dict['Graph'],
            "agent_state": state_dict['Agent_State'],
            "image": state_dict['Current_Frame']
        }
        await self.send_message_reply(self.websocket, "get_env", data.get("msg_id"), content=content)

    async def send_message_reply(
        self,
        websocket,
        msg_type,
        msg_id,
        code=ErrorCode.SUCCESS,
        msg="success",
        content=None,
    ):
        """
        发送统一格式的响应
        :param websocket: WebSocket连接
        :param msg_type: 消息类型
        :param msg_id: 消息ID
        :param code: 错误码
        :param msg: 错误信息
        :param content: 响应内容
        """
        reply = {
            "msg_type": f"{msg_type}_reply",
            "msg_id": msg_id,
            "code": code,
            "msg": msg,
            "content": content
        }
        await websocket.send(json.dumps(reply))
        self.logger.info(f"Successfully sent {msg_type}_reply to planning server")

    def get_timestamp(self):
        return datetime.now().isoformat(timespec='milliseconds') + 'Z'

    async def send_user_input(self, message):
        if not self.websocket:
            self.logger.error("Failed to send user input to planning server, websocket is not connected")
            return False

        user_input = {
            "msg_type": "human_interact",
            "msg_id": str(uuid.uuid4()),
            "content": {
                "text": message,
                "human_id": '0',
                "timestamp": self.get_timestamp()
            }
        }

        await self.websocket.send(json.dumps(user_input))
        self.logger.info(f"Successfully sent user input to planning server: {user_input}")
        return True

    async def send_action_feedback(self, action_feedback):
        if not self.websocket:
            self.logger.error("Failed to send action feedback to planning server, websocket is not connected")
            return False
        # if action_feedback["stand_nav_point_id"] == '':
        #     self.logger.warning("stand_nav_point_id is empty")

        action_feedback_message = {
            "msg_type": "action_feedback",
            "msg_id": str(uuid.uuid4()),
            "content": {
                "status": action_feedback['status'],
                "last_action": self.last_action,
                "error_message": action_feedback['error_message'],
                "agent_state": {
                    "stand": action_feedback["stand_nav_point_id"]
                }
            }
        }

        await self.websocket.send(json.dumps(action_feedback_message))
        self.logger.info(f"Successfully sent action feedback to planning server: {action_feedback_message}")
        return True

    async def handle_user_input(self):
        if not self.websocket:
            self.logger.error("Failed to handle user input from planning server, websocket is not connected")
            return

        while self.running:
            # Send human interact message
            try:
                user_input = await asyncio.wait_for(self._input_queue.get(), timeout=0.5)
                self._input_queue.task_done()
                if user_input.lower() == 'exit':
                    self.running = False
                    break
                self.logger.info(f"Sending user input: {user_input}")
                await self.send_user_input(user_input)
                # await asyncio.sleep(3)
            except asyncio.TimeoutError:
                # Check running status periodically
                if not self.running:
                    break
                continue
            except websockets.exceptions.ConnectionClosed:
                self.logger.error("Connection closed in handle_user_input")
                raise
            except Exception as e:  # pylint: disable=broad-except
                self.logger.error(f"Failed to get user input from queue: {e}")
                raise

    # ROS action feedback 回调（触发navigate消息的on arrival）
    async def handle_action_feedback(self):
        if not self.websocket:
            self.logger.error("Failed to handle action feedback from planning server, websocket is not connected")
            return
        while self.running:
            # Send action feedback message
            try:
                action_feedback = await asyncio.wait_for(self._action_feedback_queue.get(), timeout=0.5)
                self._action_feedback_queue.task_done()
                self.logger.info(f"Sending action feedback: {action_feedback}")
                await self.send_action_feedback(action_feedback)
                # await asyncio.sleep(3)
            except asyncio.TimeoutError:
                # Check running status periodically
                if not self.running:
                    break
                continue
            except websockets.exceptions.ConnectionClosed:
                self.logger.error("Connection closed in handle_user_input")
                raise
            except Exception as e:  # pylint: disable=broad-except
                self.logger.error(f"Failed to get action feedback from queue: {e}")
                raise

    def enqueue_user_input(self, user_input: str):
        """Thread-safe method to put message into queue"""
        if self._loop is None:
            return

        # Put message into queue from external thread
        self._loop.call_soon_threadsafe(
            self._input_queue.put_nowait,
            user_input
        )

    def enqueue_action_feedback(self, action_feedback: dict):
        """Thread-safe method to put message into queue"""
        if self._loop is None:
            return

        # Put message into queue from external thread
        self._loop.call_soon_threadsafe(
            self._action_feedback_queue.put_nowait,
            action_feedback
        )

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

        # 清空action队列
        self._clear_action_queue()

        # 取消所有测试模式的模拟任务
        if self.test_mode and self.test_action_feedback_tasks:
            for task in self.test_action_feedback_tasks.values():
                if not task.done():
                    task.cancel()
            self.test_action_feedback_tasks.clear()

        if hasattr(self, '_thread') and self._thread.is_alive():
            self._thread.join(timeout=5)

    def action_feed_back_callback(self, msg):
        action_feedback = {}
        if msg.status == 0:
            action_feedback['status'] = 'success'
            action_feedback['error_message'] = msg.error_message
            action_feedback['stand_nav_point_id'] = msg.stand_nav_point_id
            self.enqueue_action_feedback(action_feedback)
        else:
            action_feedback['status'] = 'error'
            action_feedback['error_message'] = msg.error_message
            action_feedback['stand_nav_point_id'] = msg.stand_nav_point_id
            self.enqueue_action_feedback(action_feedback)

    def image_callback(self, msg):
        """Callback for KinectImages message. Assumes BGR color space image"""
        if not self.use_ros or not self.bridge:
            return
        try:
            # Decode color image (JPEG)
            color_img = self.bridge.compressed_imgmsg_to_cv2(msg.color_image)
            # Convert BGR to RGB
            color_img = cv2.cvtColor(color_img, cv2.COLOR_BGR2RGB)
            self.latest_color_img = color_img
        except Exception as e:  # pylint: disable=broad-except
            self.logger.error(f"❌ 图像处理失败: {e}")

    def set_current_session_id(self, session_id: int):
        """设置当前会话ID"""
        self.current_session_id = session_id

    def get_status_info(self) -> dict:
        """获取客户端状态信息"""
        return {
            'robot_id': self.robot_id,
            'scene': self.planning_scene,
            'test_mode': self.test_mode,
            'use_ros': self.use_ros
        }

    async def _simulate_action_feedback(self, actions_list: list):
        """测试模式下模拟action feedback，模拟真机流程"""
        for action in actions_list:
            action_type = action.get("action", "").split('(')[0]
            action_id = action.get("action_id", "")

            if action_type.lower() in ["navigate", "find_object", "face_detect"] or \
               action_type.lower() in ["two_hand_kiss", "left_kiss", "right_kiss", "hands_up", "clap",
                                     "high_five", "hug", "right_heart", "reject", "right_hand_up",
                                     "x_ray", "face_wave", "high_wave", "shake_hand", "handshake"]:

                if action_type.lower() in ["navigate", "find_object", "face_detect"]:
                    # 导航和人脸检测动作：5-8秒随机延迟
                    delay = random.uniform(5.0, 8.0)
                    self.logger.info(f"🧪 [Test] 收到{action_type}动作，将在{delay:.1f}秒后模拟成功反馈")
                else:
                    # 机器人行为动作：0.5秒延迟
                    delay = 0.5
                    self.logger.info(f"🧪 [Test] 收到{action_type}动作，将在{delay}秒后模拟成功反馈")

                task = asyncio.create_task(
                    self._delayed_feedback(
                        action_id, action_type, action.get("action", ""), delay
                    )
                )
                self.test_action_feedback_tasks[action_id] = task
                task.add_done_callback(lambda t, aid=action_id: self.test_action_feedback_tasks.pop(aid, None))
            else:
                # Rotation actions和其他不支持的动作不发送feedback
                self.logger.info(f"🧪 [Test] 收到{action_type}动作，真机上不发送feedback")

    async def _delayed_feedback(self, action_id: str, action_type: str, action_content: str, delay: float):
        """通用的延迟发送模拟feedback"""
        try:
            await asyncio.sleep(delay)

            # 提取目标信息
            if action_type.lower() in ["navigate", "find_object"]:
                if '(' in action_content and ')' in action_content:
                    target_location = action_content.split('(')[1].split(')')[0]
                else:
                    target_location = 'unknown_location'
                stand_nav_point_id = target_location
            elif action_type.lower() == "face_detect":
                if '(' in action_content and ')' in action_content:
                    target_person = action_content.split('(')[1].split(')')[0]
                else:
                    target_person = 'unknown_person'
                stand_nav_point_id = target_person
            else:
                stand_nav_point_id = ''

            action_feedback = {
                'status': 'success',
                'error_message': '',
                'stand_nav_point_id': stand_nav_point_id
            }
            self.logger.info(f"🧪 [Test] 模拟{action_type}动作成功反馈: {action_feedback}")
            await self.send_action_feedback(action_feedback)
        except asyncio.CancelledError:
            self.logger.info(f"🧪 [Test] 模拟{action_type}动作反馈被取消")
        except Exception as e:  # pylint: disable=broad-except
            self.logger.error(f"🧪 [Test] 模拟{action_type}动作反馈失败: {e}")

    def _is_navigate_action(self, action: dict) -> bool:
        """判断是否为navigate类型的action"""
        action_type = action.get("action", "").split('(')[0].lower()
        return action_type in ["navigate", "find_object", "face_detect"]

    async def _process_action_queue(self):
        """按时间间隔处理action队列，发送单个action到ROS topic"""
        while self.running and self.action_queue:
            try:
                action = self.action_queue.pop(0)
                action_type = action.get("action", "").split('(')[0]
                action_id = action.get("action_id", "")

                # self.logger.info(f"🤖 [Action] Sending action: {action_type} (ID: {action_id})")

                # 发送单个action到ROS topic
                if not self.test_mode and self.planning_actions_pub:
                    try:
                        msg = RosMessages.PlanningActions()
                        action_msg = RosMessages.PlanningAction()
                        action_msg.id = str(action_id)
                        action_msg.type = action_type
                        action_content = action.get("action", "")
                        if '(' in action_content and ')' in action_content:
                            action_msg.argument = action_content.split('(')[1].split(')')[0]
                        else:
                            action_msg.argument = ""
                        msg.actions.append(action_msg)
                        msg.interrupt = False

                        self.planning_actions_pub.publish(msg)
                        self.logger.info(f"🤖 [Action] Published single action to ROS: {action_type}")
                    except Exception as e:  # pylint: disable=broad-except
                        self.logger.error(f"❌ [Action] Failed to publish action: {e}")
                else:
                    self.logger.info(f"🧪 [Test] Simulating single action: {action_type} (ID: {action_id})")

                await asyncio.sleep(self.action_send_interval)

            except asyncio.CancelledError:
                self.logger.info("🔄 [Action] Action队列处理被取消")
                break
            except Exception as e:  # pylint: disable=broad-except
                self.logger.error(f"❌ [Action] 处理action队列时出错: {e}")
                break

        # 队列处理完成，清空任务引用
        self.action_queue_task = None
        self.logger.info("✅ [Action Queue] Action队列处理完成")

    def _clear_action_queue(self):
        """清空action队列并取消当前处理任务"""
        if self.action_queue_task and not self.action_queue_task.done():
            self.action_queue_task.cancel()
            self.action_queue_task = None

        self.action_queue.clear()
        self.logger.info("🤖 [Action] Cleared action queue")

    async def _send_actions_immediately(self, actions_list: list):
        """立即发送actions到ROS topic（用于navigate类型）"""
        if not actions_list:
            return

        if not self.test_mode and self.planning_actions_pub:
            try:
                msg = RosMessages.PlanningActions()
                for action in actions_list:
                    action_msg = RosMessages.PlanningAction()
                    action_msg.id = str(action.get("action_id", ""))
                    action_msg.type = action.get("action", "").split('(')[0]
                    action_content = action.get("action", "")
                    if '(' in action_content and ')' in action_content:
                        action_msg.argument = action_content.split('(')[1].split(')')[0]
                    else:
                        action_msg.argument = ""
                    msg.actions.append(action_msg)
                msg.interrupt = False

                self.planning_actions_pub.publish(msg)
                self.logger.info(f"🤖 [Action] Published {len(actions_list)} navigate actions immediately to ROS")
            except Exception as e:  # pylint: disable=broad-except
                self.logger.error(f"❌ [Action] Failed to publish navigate actions: {e}")
        else:
            # 测试模式下只打印日志
            for action in actions_list:
                action_type = action.get("action", "").split('(')[0]
                action_id = action.get("action_id", "")
                self.logger.info(f"🧪 [Test] Simulating navigate action: {action_type} (ID: {action_id})")

    def _add_actions_to_queue(self, actions_list: list):
        """将actions添加到队列中"""
        non_navigate_actions = [action for action in actions_list if not self._is_navigate_action(action)]

        if non_navigate_actions:
            self.action_queue.extend(non_navigate_actions)
            # self.logger.info(f"🤖 [Action] Added {len(non_navigate_actions)} non-navigate actions to queue")

            if self.action_queue_task is None or self.action_queue_task.done():
                self.action_queue_task = asyncio.create_task(self._process_action_queue())
                # self.logger.info("🤖 [Action] Started action queue processing task")
        else:
            self.logger.info("🤖 [Action] No non-navigate actions to add to queue")

    async def run_coroutine(self):
        self.running = True
        self._loop = asyncio.get_running_loop()
        self._input_queue = asyncio.Queue()
        self._action_feedback_queue = asyncio.Queue()

        # 条件初始化ROS相关组件
        if self.use_ros:
            try:
                # 图像订阅
                RosBridge.create_subscription(
                    self.ros_node,
                    'perception/rgbd_images',
                    RosMessages.KinectImages,
                    self.image_callback,
                    queue_size=20
                )
                self.bridge = CvBridge()

                # 输入订阅
                # 这部分逻辑改为直接请求planning服务并调用tts
                # RosBridge.create_subscription(
                #     self.ros_node,
                #     'perception/planning/human_interact',
                #     RosMessages.HumanInteract,
                #     self.planning_human_interact_callback,
                #     queue_size=10
                # )
                RosBridge.create_subscription(
                    self.ros_node,
                    'perception/planning/action_feed_back',
                    RosMessages.PlanningActionFeedBack,
                    self.action_feed_back_callback,
                    queue_size=10
                )

                # 输出发布器
                self.planning_actions_pub = RosBridge.create_publisher(
                    self.ros_node,
                    msg_type=RosMessages.PlanningActions,
                    topic="perception/planning/actions_callback",
                    queue_size=10
                )
                self.logger.info("✅ ROS组件初始化成功")
            except Exception as e:  # pylint: disable=broad-except
                self.logger.error(f"❌ ROS组件初始化失败: {e}")
                self.use_ros = False
        else:
            self.logger.info("🔄 [Planning] 未使用ROS，跳过ROS组件初始化")

        while self.running:
            retry_delay = 5
            try:
                # Attempt connection
                if await self.connect():
                    if await self.initialize():
                        # Create tasks after successful initialization
                        message_task = asyncio.create_task(self.handle_messages())
                        input_task = asyncio.create_task(self.handle_user_input())
                        action_feedback_task = asyncio.create_task(self.handle_action_feedback())

                        # Wait for any task to complete (including connection failures)
                        _, pending = await asyncio.wait(
                            [message_task, input_task, action_feedback_task],
                            return_when=asyncio.FIRST_EXCEPTION
                        )

                        # Cancel remaining tasks
                        for task in pending:
                            task.cancel()
                            try:
                                await task
                            except asyncio.CancelledError:
                                pass
                else:
                    self.logger.error(f"Connection attempt failed, retrying in {retry_delay} seconds")

            except websockets.exceptions.ConnectionClosed as e:
                self.logger.error(f"Connection error: {str(e)}")
            except Exception as e:  # pylint: disable=broad-except
                self.logger.error(f"Unexpected error: {str(e)}")
            finally:
                # Cleanup existing connection
                if self.websocket:
                    await self.websocket.close()
                    self.websocket = None

                self.logger.warning(f"Attempting reconnect in {retry_delay} seconds...")
                await asyncio.sleep(retry_delay)
