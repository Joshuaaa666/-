import time
import numpy as np
import sounddevice as sd
from embodied_perception.common.utils.colored_logger import ColoredLogger


logger = ColoredLogger.get_logger(__name__)

# TRTC API 导入
try:
    from .trtc_asr_client import TRTCASRClient
    from .trtc_tts_client import TRTCTTSClient
    TRTC_API_AVAILABLE = True
except Exception as e:  # pylint: disable=broad-except
    logger.warning(f"TRTC API not available: {e}")
    TRTCASRClient = None  # pylint: disable=invalid-name
    TRTCTTSClient = None  # pylint: disable=invalid-name
    TRTC_API_AVAILABLE = False


class TRTCASRCallback:
    """TRTC ASR 回调类"""

    def __init__(self):
        self.last_audio_time = time.time()
        self.should_stop = False
        self.result = None
        self.stream = None
        self.is_paused = False
        self.is_stopped = False
        self.asr_client = None

    def reset(self):
        self.should_stop = False
        self.result = None
        self.is_stopped = False
        if self.stream and not self.stream.active:
            logger.info("重启音频流...")
            self.stream.start()

        try:
            if self.asr_client and TRTC_API_AVAILABLE:
                self.asr_client = TRTCASRClient(result_callback=self._on_asr_result)
                self.asr_client.start_stream()
        except Exception as e:  # pylint: disable=broad-except
            logger.error(f"ASR client重新初始化失败: {e}")

    def pause(self):
        self.is_paused = True
        if self.stream and self.stream.active:
            self.stream.stop()

    def resume(self):
        self.is_paused = False
        if self.stream and not self.stream.active:
            self.stream.start()

    def _on_asr_result(self, text):
        if text and text.strip():
            self.result = text
            self.should_stop = True

    def on_open(self) -> None:
        try:
            if self.stream is None:
                # 采样率/参数需与麦克风与TRTC ASR配置一致
                self.stream = sd.InputStream(
                    samplerate=16000,
                    channels=1,
                    dtype='int16',
                    blocksize=3200,
                    callback=self.audio_callback,
                )
            if not self.stream.active:
                self.stream.start()

            if TRTC_API_AVAILABLE:
                self.asr_client = TRTCASRClient(result_callback=self._on_asr_result)
                self.asr_client.start_stream()
                logger.info("TRTC ASR client 已启动")
            else:
                logger.error("TRTC ASR客户端不可用")

        except Exception as e:  # pylint: disable=broad-except
            logger.error(f"ASR client 初始化失败: {e}")
            import traceback
            traceback.print_exc()
            raise

    def on_close(self) -> None:
        self.is_stopped = True
        if self.stream:
            self.stream.stop()
            self.stream.close()
            self.stream = None

        if self.asr_client:
            try:
                self.asr_client.end_stream()
            except Exception as e:  # pylint: disable=broad-except
                logger.error(f"关闭ASR client时出错: {e}")

    def audio_callback(self, indata, frames, time_info, status):  # pylint: disable=unused-argument
        if status:
            logger.info(f'Stream status:{status}')
        if self.stream and not self.is_paused and not self.is_stopped:
            try:
                if self.asr_client:
                    self.asr_client.send_chunk(indata.tobytes())
            except Exception as e:  # pylint: disable=broad-except
                logger.error(f"Error in audio_callback: {e}")


class TRTCTTSCallback:
    """TRTC TTS 回调类"""

    def __init__(self, use_g1_audio=False, g1_audio_manager=None, audio_manager=None):
        self.stream = None
        self.use_g1_audio = use_g1_audio
        self.g1_audio_manager = g1_audio_manager
        self.tts_client = TRTCTTSClient() if TRTC_API_AVAILABLE else None
        self.audio_manager = audio_manager
        self.task_id = None
        # TTS输出参数（需与TRTC TTS配置一致；若必要可在首次流到达时再lazy-init）
        self.sample_rate = 24000
        self.channels = 1
        self.dtype = 'int16'

    def on_open(self):
        if self.audio_manager:
            self.task_id = self.audio_manager.current_tts_task_id

        if not self.use_g1_audio:
            try:
                if self.stream is None:
                    self.stream = sd.OutputStream(
                        samplerate=self.sample_rate,
                        channels=self.channels,
                        dtype=self.dtype,
                    )
                self.stream.start()
            except Exception as e:  # pylint: disable=broad-except
                logger.error(f"PC音频输出启动失败: {e}")
                import traceback
                traceback.print_exc()

    def on_error(self, response):
        logger.error('TRTC TTS failed, response is %s' % str(response))

    def on_close(self):
        if self.stream:
            self.stream.stop()
            self.stream.close()
            self.stream = None

    def synthesize_and_play(self, text):
        try:
            if self.audio_manager:
                self.task_id = self.audio_manager.current_tts_task_id
                logger.info(f"[TTS] TRTC synthesis started, task ID: {self.task_id}")

            if not self.tts_client:
                logger.error("❌ TRTC TTS客户端不可用")
                return

            for chunk in self.tts_client.synthesize_to_stream(text):
                if (self.audio_manager and
                        hasattr(self.audio_manager, 'current_tts_task_id') and
                        self.task_id != self.audio_manager.current_tts_task_id):
                    logger.info("🚫 TTS任务已被新任务替换，停止播放")
                    break

                # 首包计时 (TRTC)
                if (self.audio_manager and
                        not self.audio_manager.tts_first_packet_received and
                        self.audio_manager.tts_start_time):
                    tts_first_packet_duration = time.time() - self.audio_manager.tts_start_time
                    logger.info(f"[TTS Cost] TRTC first packet time: {tts_first_packet_duration:.3f}s")
                    self.audio_manager.tts_first_packet_received = True
                    if self.audio_manager:
                        self.audio_manager.is_speaking = True

                if self.use_g1_audio and self.g1_audio_manager:
                    self.g1_audio_manager.play_stream("robot_speak", "tts_stream", chunk, self.sample_rate)
                else:
                    if not self.stream or not self.stream.active:
                        self.on_open()
                    if self.stream and self.stream.active:
                        audio_array = np.frombuffer(chunk, dtype=self.dtype)
                        try:
                            self.stream.write(audio_array)
                        except Exception as e:  # pylint: disable=broad-except
                            msg = str(e)
                            if 'PaErrorCode -9986' in msg or 'PaErrorCode -9983' in msg:
                                pass
                            else:
                                raise
            logger.info("[TTS] TRTC synthesis completed")
            if self.audio_manager:
                self.audio_manager.is_speaking = False

        except Exception as e:  # pylint: disable=broad-except
            logger.error(f"Error in synthesize_and_play: {e}")
            if self.audio_manager:
                self.audio_manager.is_speaking = False
            import traceback
            traceback.print_exc()
