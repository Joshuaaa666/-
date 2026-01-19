import os
import sys
import time
import uuid
import json
import queue
import threading
import base64
import hashlib
import hmac
import urllib.parse
import websocket

from embodied_perception.common.utils.colored_logger import ColoredLogger


"""
使用腾讯云TRTC ASR服务(AI Talk)合成语音
"""


class TRTCASRClient:

    def __init__(self, result_callback=None):

        self.logger = ColoredLogger.get_logger(__name__)
        try:
            current_dir = os.path.dirname(os.path.abspath(__file__))
            parent_dir = os.path.dirname(current_dir)
            if parent_dir not in sys.path:
                sys.path.insert(0, parent_dir)

            from config.config_loader import config
            trtc_config = config.get_trtc_config()
            asr_config = trtc_config['asr']
            audio_proc_config = config.get_audio_config()['processing']
        except Exception as e:  # pylint: disable=broad-except
            raise RuntimeError(f"无法加载TRTC ASR配置: {e}")

        self.appid = os.getenv("TRTC_APP_ID")
        self.secret_id = os.getenv("TENCENTCLOUD_SECRET_ID")
        self.secret_key = os.getenv("TENCENTCLOUD_SECRET_KEY")
        if not self.secret_id or not self.secret_key or not self.appid:
            raise EnvironmentError("环境变量未设置 TENCENTCLOUD_SECRET_ID/TENCENTCLOUD_SECRET_KEY/TRTC_APP_ID")

        self.result_callback = result_callback

        self.ws_url = f"wss://asr.cloud.tencent.com/asr/v2/{self.appid}"
        self.voice_id = str(uuid.uuid4())

        self.chunk_size = asr_config.get('chunk_size')
        self.sample_rate = audio_proc_config['samples_per_sec']

        self._reset_stream_state()

    def _reset_stream_state(self):

        self.ws = None
        self.is_connected = False
        self.is_handshake_done = False
        self.is_processing = False
        self.audio_queue = queue.Queue()
        self.final_result = ""
        self.processing_thread = None

    def _generate_signature(self, params):

        sorted_params = sorted(params.items())

        host_path = f"asr.cloud.tencent.com/asr/v2/{self.appid}"
        query_string = urllib.parse.urlencode(sorted_params)
        sign_str = f"{host_path}?{query_string}"

        signature = base64.b64encode(
            hmac.new(
                self.secret_key.encode('utf-8'),
                sign_str.encode('utf-8'),
                hashlib.sha1
            ).digest()
        ).decode('utf-8')

        return signature

    def _build_url(self):

        timestamp = int(time.time())
        params = {
            "secretid": self.secret_id,
            "timestamp": timestamp,
            "expired": timestamp + 3600,
            "nonce": int(time.time() * 1000) % 10000000,
            "engine_model_type": "16k_zh_en",
            "voice_id": self.voice_id,
            "voice_format": 1,
            "needvad": 1
        }
        signature = self._generate_signature(params)
        params["signature"] = signature
        query = urllib.parse.urlencode(params)
        return f"{self.ws_url}?{query}"

    def _on_message(self, ws, message):

        try:
            data = json.loads(message)

            if not self.is_handshake_done and data.get("code") == 0 and "voice_id" in data:
                self.is_handshake_done = True
                return

            if data.get("code") == 0 and "result" in data:
                result = data["result"]
                text = result.get("voice_text_str", "")
                slice_type = result.get("slice_type", -1)

                if slice_type == 2:  # 意味着一段话识别结束，voice_text_str为稳态结果
                    self.final_result = text
                    if self.result_callback:
                        self.result_callback(text)

            # 检查最终结果
            if data.get("final") == 1:
                self.is_processing = False

            # 检查是否有error
            if data.get("code") != 0:
                self.logger.error(f"TRTC ASR服务错误: {data.get('message', '未知错误')}")
                self.is_processing = False

        except Exception as e:  # pylint: disable=broad-except
            self.logger.error(f"TRTC ASR消息处理错误: {e}")

    def _on_error(self, ws, error):
        self.logger.error(f"TRTC ASR错误: {error}")
        self.is_processing = False

    def _on_close(self, ws, close_status_code, close_msg):
        self.is_connected = False
        self.is_processing = False
        self.is_handshake_done = False

    def _on_open(self, ws):
        self.is_connected = True

    def _process_audio_queue(self):

        timeout = 10
        start_time = time.time()
        while not self.is_handshake_done and (time.time() - start_time) < timeout:
            time.sleep(0.1)

        if not self.is_handshake_done:
            self.logger.warning("TRTC ASR握手超时")
            return

        while self.is_processing:
            try:
                chunk = self.audio_queue.get(timeout=1.0)
                if chunk is None:
                    # 发送结束信号
                    self.ws.send(json.dumps({"type": "end"}))
                    break
                if self.ws and self.is_connected and self.is_handshake_done:
                    self.ws.send(chunk, websocket.ABNF.OPCODE_BINARY)
                time.sleep(0.04)  # 40ms
            except queue.Empty:
                continue
            except Exception as e:  # pylint: disable=broad-except
                self.logger.error(f"TRTC ASR音频发送错误: {e}")
                break

    def start_stream(self):

        self._reset_stream_state()
        self.voice_id = str(uuid.uuid4())

        url = self._build_url()

        self.ws = websocket.WebSocketApp(
            url,
            on_message=self._on_message,
            on_error=self._on_error,
            on_close=self._on_close,
            on_open=self._on_open,
            header={"X-Business-Name": "RoboticsX"}
        )

        # 启动websocket
        ws_thread = threading.Thread(target=self.ws.run_forever)
        ws_thread.daemon = True
        ws_thread.start()

        timeout = 10
        start_time = time.time()
        while not self.is_connected and (time.time() - start_time) < timeout:
            time.sleep(0.1)

        if not self.is_connected:
            self.logger.error("TRTC ASR WebSocket连接失败")
            return

        # 启动音频处理
        self.is_processing = True
        self.processing_thread = threading.Thread(target=self._process_audio_queue)
        self.processing_thread.daemon = True
        self.processing_thread.start()

    def send_chunk(self, chunk: bytes):

        if not self.is_processing:
            self.logger.warning("TRTC ASR未启动。请先调用 start_stream()")
            return
        self.audio_queue.put(chunk)

    def end_stream(self) -> str:

        if not self.is_processing:
            return self.final_result

        self.audio_queue.put(None)
        self.is_processing = False

        if self.processing_thread:
            self.processing_thread.join(timeout=1.0)

        if self.ws:
            self.ws.close()

        return self.final_result
