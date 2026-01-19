"""
DashScope API 模块
包含ASR和TTS的回调类
"""

import time
import numpy as np
import sounddevice as sd
from embodied_perception.common.utils.colored_logger import ColoredLogger


logger = ColoredLogger.get_logger(__name__)


# DashScope API导入
try:
    from dashscope.audio.asr import RecognitionCallback, RecognitionResult
    from dashscope.audio.tts import ResultCallback
    # CosyVoice v2 imports
    # pylint: disable=wildcard-import
    from dashscope.audio.tts_v2 import *
    # pylint: enable=wildcard-import
    DASHSCOPE_API_AVAILABLE = True
except ImportError:
    logger.warning("DashScope API not available.")
    RecognitionCallback = object  # 提供基类
    ResultCallback = object
    DASHSCOPE_API_AVAILABLE = False


class DashScopeASRCallback(RecognitionCallback):
    """DashScope ASR回调类 - 用于文件识别"""
    def __init__(self):
        super().__init__()
        self.result = None
        self.is_completed = False
        self.has_error = False
        self.error_message = None

    def on_complete(self) -> None:
        """识别完成回调"""
        self.is_completed = True

    def on_error(self, result: RecognitionResult) -> None:
        """识别错误回调"""
        self.has_error = True
        self.error_message = result.message
        self.is_completed = True

    def on_event(self, result: RecognitionResult) -> None:
        """识别事件回调"""
        sentence = result.get_sentence()
        if 'text' in sentence:
            # 当句子结束时，保存最终结果
            if RecognitionResult.is_sentence_end(sentence):
                self.result = sentence['text']

    def get_final_result(self) -> str:
        """获取最终识别结果"""
        return self.result or ""


class DashScopeTTSCallback(ResultCallback):
    """DashScope TTS回调类"""
    def __init__(self, use_g1_audio=False, g1_audio_manager=None, audio_manager=None):
        super().__init__()
        self.use_g1_audio = use_g1_audio
        self.g1_audio_manager = g1_audio_manager
        self.audio_manager = audio_manager
        self.current_stream_id = None
        self.stream = None  # PC音频流
        self.task_id = None  # 当前任务ID

    def on_open(self):
        # mode_name = "G1" if self.use_g1_audio else "PC"
        # print(f'{mode_name} CosyVoice TTS连接建立')

        # 从AudioManager获取当前活跃任务ID
        if self.audio_manager:
            self.task_id = self.audio_manager.current_tts_task_id
            # print(f"🎯 DashScope TTS回调获取任务ID: {self.task_id}")

        if not self.use_g1_audio:
            # PC模式：先关闭旧流，再创建新流
            if self.stream:
                try:
                    if self.stream.active:
                        self.stream.stop()
                    self.stream.close()
                    logger.info("已关闭旧音频流")
                except Exception as e:  # pylint: disable=broad-except
                    logger.info(f"关闭旧音频流失败: {e}")
                self.stream = None

            # PC模式：创建16kHz音频流
            self.stream = sd.OutputStream(
                samplerate=16000,
                channels=1,
                dtype='int16'
            )
            self.stream.start()
        else:
            # G1模式：获取当前stream ID (不递增)
            if self.g1_audio_manager:
                self.current_stream_id = self.g1_audio_manager.get_current_stream_id()

    def on_complete(self):
        # mode_name = "G1" if self.use_g1_audio else "PC"
        logger.info(f'[TTS] Dashscope synthesis completed')
        # TTS 完成时重置 is_speaking 状态
        if self.audio_manager:
            self.audio_manager.is_speaking = False

    def on_error(self, message: str):
        # mode_name = "G1" if self.use_g1_audio else "PC"
        logger.error(f'[TTS] Dashscope synthesis error: {message}')
        # TTS 出错时重置 is_speaking 状态
        if self.audio_manager:
            self.audio_manager.is_speaking = False

    def on_close(self):
        # mode_name = "G1" if self.use_g1_audio else "PC"
        # print(f'{mode_name} CosyVoice 连接关闭')

        if not self.use_g1_audio:
            # PC模式：关闭音频流
            if self.stream:
                self.stream.stop()
                self.stream.close()
                self.stream = None

    def on_event(self, message):
        pass

    def on_data(self, data: bytes) -> None:
        # 检查是否为当前活跃任务，如果不是则跳过音频输出
        if (self.audio_manager and
                hasattr(self.audio_manager, 'current_tts_task_id')):
            if self.task_id != self.audio_manager.current_tts_task_id:
                # 只在第一次检测到过期时打印日志
                if not hasattr(self, '_logged_expired'):
                    print(f"🚫 DashScope TTS任务 {self.task_id} 已过期 ")
                    #       f"(当前活跃: {self.audio_manager.current_tts_task_id})，跳过后续音频输出")
                    self._logged_expired = True
                return

        # TTS首包计时 (DashScope)
        if (self.audio_manager and
                not self.audio_manager.tts_first_packet_received and
                self.audio_manager.tts_start_time):
            tts_first_packet_duration = time.time() - self.audio_manager.tts_start_time
            logger.info(f"[TTS Cost] DashScope first packet time: "
                  f"{tts_first_packet_duration:.3f}s")
            self.audio_manager.tts_first_packet_received = True
            # 收到第一个音频数据包时，设置 is_speaking 为 True
            if self.audio_manager:
                self.audio_manager.is_speaking = True

        if self.use_g1_audio:
            # G1模式：使用Unitree SDK输出
            if self.g1_audio_manager and self.current_stream_id is not None:
                # 对音频数据进行放大处理
                amplified_data = data
                if self.audio_manager:
                    amplified_data = self.audio_manager._amplify_audio_data(data, multiplier=1.5)

                # 使用G1AudioManager播放
                # print(f"🔊 [TTS/on_data] G1 audio stream id: {self.current_stream_id}")
                self.g1_audio_manager.play_stream(
                    "robot_speak",
                    self.current_stream_id,
                    amplified_data,
                    sample_rate=16000
                )
        else:
            # PC模式：使用sounddevice输出
            if self.stream and self.stream.active:
                audio_data = np.frombuffer(data, dtype='int16')
                try:
                    self.stream.write(audio_data)
                except Exception as e:  # pylint: disable=broad-except
                    msg = str(e)
                    if 'PaErrorCode -9986' in msg or 'PaErrorCode -9983' in msg:
                        pass
                    else:
                        raise
