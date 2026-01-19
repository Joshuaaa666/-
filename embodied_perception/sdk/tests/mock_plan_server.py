import asyncio
import json
import uuid
from datetime import datetime
import websockets


class MockPlanServer:
    def __init__(self):
        self.connected_clients = set()
        self.logger = print

    async def handler(self, websocket):
        self.connected_clients.add(websocket)
        try:
            init_msg = await websocket.recv()
            self.logger(f"Received init message: {init_msg}")

            # 启动键盘输入处理
            input_task = asyncio.create_task(self.handle_user_input(websocket))

            # 保持连接
            while True:
                try:
                    message = await websocket.recv()  # pylint: disable=unused-variable
                    # self.logger(f"Received message: {message}")
                except websockets.exceptions.ConnectionClosed:
                    break
        finally:
            self.connected_clients.remove(websocket)
            input_task.cancel()

    async def handle_user_input(self, websocket):
        while True:
            print("Handling")
            # 从标准输入获取命令
            user_input = await asyncio.get_event_loop().run_in_executor(
                None, input, "Enter command (get_env/navigate/<any_action_name>): "
            )

            if user_input.strip().lower() == "get_env":
                await self.send_get_env(websocket)
            elif user_input.startswith("face_detect"):
                await self.send_face_track(websocket, user_input)
            # 输入 exit 退出输入循环
            elif user_input.startswith("exit"):
                break
            else:
                await self.send_actions(websocket, user_input)

    async def send_get_env(self, websocket):
        message = {
            "msg_type": "get_env",
            "msg_id": str(uuid.uuid4()),
            "content": {
            }
        }
        await websocket.send(json.dumps(message))
        self.logger("Sent get_env message")

    async def send_actions(self, websocket, command):
        # 解析类似 navigate(room_0) 的命令
        action = command.split('(')[0]
        target = command.split('(')[1].split(')')[0]

        action_msg = {
            "msg_type": "actions",
            "msg_id": str(uuid.uuid4()),
            "content": {
                "actions": [{
                    "action_id": str(uuid.uuid4()),
                    "action": f"{action}({target})",
                    "thought": "Moving to target location"
                }],
                "interrupt": False
            }
        }
        await websocket.send(json.dumps(action_msg))
        self.logger(f"Sent navigation actions for {target}")

    async def send_face_track(self, websocket, command):
        # 解析类似 navigate(room_0) 的命令，提取目标
        target = command.split('(')[1].split(')')[0]

        self.logger(f"Sending face tracking actions for {target}")

        action_msg = {
            "msg_type": "actions",  # 消息类型
            "msg_id": str(uuid.uuid4()),  # 唯一消息ID
            "content": {
                "actions": [{
                    "action_id": str(uuid.uuid4()),  # 动作唯一ID
                    "action": f"face_detect({target})",  # 动作内容
                    "thought": "Tracking target face"  # 备注
                }],
                "interrupt": False  # 是否中断
            }
        }
        await websocket.send(json.dumps(action_msg))  # 发送动作消息
        self.logger(f"Sent face tracking actions for {target}")

    def _get_timestamp(self):
        return datetime.now().isoformat(timespec='milliseconds') + 'Z'


async def main():
    import argparse
    parser = argparse.ArgumentParser(description='WebSocket Mock Server')
    parser.add_argument('--ip', type=str, default='localhost',
                       help='Server IP address (default: localhost)')
    args = parser.parse_args()

    mock_planserver = MockPlanServer()
    async with websockets.serve(mock_planserver.handler, args.ip, 8765):
        print(f"Mock WebSocket server started on ws://{args.ip}:8765")
        await asyncio.Future()  # 永久运行


if __name__ == "__main__":
    asyncio.run(main())
