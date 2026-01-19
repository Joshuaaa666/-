"""
音频客户端 - 调用ASR/TTS云服务
"""

import os
import time
import wave
from embodied_perception.common.utils.colored_logger import ColoredLogger


logger = ColoredLogger.get_logger(__name__)


try:
    import sys
    current_dir = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, current_dir)
    CONFIG_AVAILABLE = True
except ImportError:
    CONFIG_AVAILABLE = False

try:
    from api.wechat_asr_client import WechatASRClient
    from api.wechat_tts_client import WechatTTSClient
    WECHAT_API_AVAILABLE = True
except ImportError:
    WechatASRClient = None
    WechatTTSClient = None
    WECHAT_API_AVAILABLE = False


class AudioClient:

    def __init__(self):
        if not WECHAT_API_AVAILABLE:
            raise RuntimeError("❌ WeChat API不可用")
        self.tts_client = WechatTTSClient()

    def asr_infer(self, audio_file_path: str) -> str:
        asr_start_time = time.time()
        try:
            if not os.path.exists(audio_file_path) or os.path.getsize(audio_file_path) == 0:
                return ""

            result_text = ""
            def result_callback(text):
                nonlocal result_text
                result_text = text

            asr_client = WechatASRClient(result_callback=result_callback)
            with wave.open(audio_file_path, 'rb') as wav_file:
                asr_client.start_stream()
                frames_per_chunk = 16000
                while True:
                    frames = wav_file.readframes(frames_per_chunk)
                    if not frames:
                        break
                    asr_client.send_chunk(frames)
                final_result = asr_client.end_stream()

            asr_total_time = time.time() - asr_start_time
            final_text = result_text or final_result

            if final_text:
                logger.info(f"🎤 ASR: {final_text} ({asr_total_time:.2f}s)")
                return final_text
            return ""

        except Exception as e:  # pylint: disable=broad-except
            asr_total_time = time.time() - asr_start_time
            logger.error(f"❌ ASR失败: {e} ({asr_total_time:.2f}s)")
            return ""

    def tts_infer(self, text: str, audio_callback):
        if not text or not text.strip():
            return

        try:
            for audio_chunk in self.tts_client.synthesize_to_stream(text):
                if audio_chunk:
                    audio_callback(audio_chunk)
        except Exception as e:  # pylint: disable=broad-except
            logger.error(f"❌ TTS合成失败: {e}")

    def cleanup(self):
        pass
