import threading
import queue
import time
import numpy as np
import sounddevice as sd
from embodied_perception.common.utils.colored_logger import ColoredLogger


logger = ColoredLogger.get_logger(__name__)


# WeChat API 导入
try:
    from .wechat_asr_client import WechatASRClient
    from .wechat_tts_client import WechatTTSClient
    WECHAT_API_AVAILABLE = True
except ImportError:
    logger.warning("WeChat API not available.")
    WechatASRClient = None
    WechatTTSClient = None
    WECHAT_API_AVAILABLE = False


class WeChatASRCallback:
    """智聆ASR回调类"""
    def __init__(self):
        self.last_audio_time = time.time()
        self.should_stop = False
        self.result = None
        self.stream = None
        self.is_paused = False
        self.is_stopped = False
        self.asr_client = None
        self.audio_queue = queue.Queue()
        self.processing_thread = None

    def reset(self):
        self.should_stop = False
        self.result = None
        self.is_stopped = False
        if self.stream and not self.stream.active:
            logger.info("重启音频流...")
            self.stream.start()

        try:
            if self.asr_client:
                self.asr_client = WechatASRClient(result_callback=self._on_asr_result)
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
                self.stream = sd.InputStream(
                    samplerate=16000,
                    channels=1,
                    dtype='int16',
                    blocksize=3200,
                    callback=self.audio_callback
                )
            if not self.stream.active:
                self.stream.start()

            self.asr_client = WechatASRClient(result_callback=self._on_asr_result)
            self.asr_client.start_stream()
            logger.info("ASR client 已启动")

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

        # 关闭ASR client
        if self.asr_client:
            try:
                self.asr_client.end_stream()
            except Exception as e:  # pylint: disable=broad-except
                logger.error(f"关闭ASR client时出错: {e}")

    def audio_callback(self, indata, frames, time, status):
        if status:
            logger.info(f'Stream status:{status}')
        if self.stream and not self.is_paused and not self.is_stopped:
            try:
                if self.asr_client:
                    self.asr_client.send_chunk(indata.tobytes())
            except Exception as e:  # pylint: disable=broad-except
                logger.error(f"Error in audio_callback: {e}")


class WeChatTTSCallback:
    """智聆TTS回调类"""
    def __init__(self, use_g1_audio=False, g1_audio_manager=None, audio_manager=None):
        self.use_g1_audio = use_g1_audio
        self.g1_audio_manager = g1_audio_manager
        self.tts_client = WechatTTSClient() if WECHAT_API_AVAILABLE else None
        self.audio_manager = audio_manager
        self.current_stream_id = None
        self.task_id = None  # 当前任务ID

        self._playback_thread = None
        self._stop_playback = threading.Event()
        self.audio_queue = queue.Queue()

        if not self.use_g1_audio:
            self._start_playback_thread()

    def _start_playback_thread(self):
        if self._playback_thread is None or not self._playback_thread.is_alive():
            self._stop_playback.clear()
            self._playback_thread = threading.Thread(target=self._playback_loop, daemon=True)
            self._playback_thread.start()
            logger.info("PC播放线程已启动.")

    def _playback_loop(self):
        stream = None
        try:
            stream = sd.OutputStream(samplerate=24000, channels=1, dtype='int16')
            stream.start()
            while not self._stop_playback.is_set():
                try:
                    chunk = self.audio_queue.get(timeout=0.1)
                    if chunk is None:
                        break

                    # 队列中有数据时
                    if self.audio_manager and not self.audio_manager.is_speaking:
                        self.audio_manager.is_speaking = True

                        # [PERF_METRIC] 8: robot speaker begin (PC)
                        # This is the first chunk being sent to the PC stream
                        logger.info(f"[PERF_METRIC] 8_ROBOT_SPEAKER_BEGIN_PC: {time.time()}")

                    stream.write(chunk)
                except queue.Empty:
                    # 队列为空时，检查是否所有tts任务都已完成
                    if self.audio_manager and self.audio_manager.is_speaking:
                        active_tts_tasks = [
                            f for f in self.audio_manager.tts_futures.values()
                            if not f.done()
                        ]
                        if not active_tts_tasks:
                            self.audio_manager.is_speaking = False
                    continue
        except Exception as e:  # pylint: disable=broad-except
            logger.error(f"播放线程错误: {e}")
        finally:
            if stream:
                stream.stop()
                stream.close()
            if self.audio_manager:
                self.audio_manager.is_speaking = False
            logger.info("PC播放线程已停止.")

    def clear_queue(self):
        """清空音频队列"""
        while not self.audio_queue.empty():
            try:
                self.audio_queue.get_nowait()
            except queue.Empty:
                break
        logger.info("音频队列已清空.")

    def cleanup(self):
        """清理播放线程"""
        if self._playback_thread and self._playback_thread.is_alive():
            self._stop_playback.set()
            self.audio_queue.put(None)
            self._playback_thread.join(timeout=1.0)
        logger.info("WeChatTTSCallback cleaned up.")

    def on_open(self):
        # 从AudioManager获取当前活跃任务ID
        if self.audio_manager:
            self.task_id = self.audio_manager.current_tts_task_id

        if self.use_g1_audio:
            # G1模式：获取当前stream ID (不递增)
            if self.g1_audio_manager:
                self.current_stream_id = self.g1_audio_manager.get_current_stream_id()
        else:
            # PC模式
            self._start_playback_thread()


    def on_error(self, response):
        logger.error('WeChat Zhiling TTS failed, response is %s' % str(response))

    def on_close(self):
        pass

    def synthesize_and_play(self, text):
        try:
            # 在开始合成前更新任务ID
            if self.audio_manager:
                self.task_id = self.audio_manager.current_tts_task_id
                logger.info(f"[TTS] WeChat synthesis started, task ID: {self.task_id}")

            if not self.tts_client:
                logger.error("❌ WeChat TTS客户端不可用")
                return

            # [PERF_METRIC] 用于标记首包
            is_first_packet = False

            for chunk in self.tts_client.synthesize_to_stream(text):
                if (self.audio_manager and
                        hasattr(self.audio_manager, 'current_tts_task_id') and
                        self.task_id != self.audio_manager.current_tts_task_id):
                    logger.info("🚫 TTS任务已被新任务替换，停止播放")
                    break

                # [PERF_METRIC] 检查是否为TTS首包
                if (self.audio_manager and
                        not self.audio_manager.tts_first_packet_received and
                        self.audio_manager.tts_start_time):

                    is_first_packet = True

                    # [PERF_METRIC] 7: tts chunk 1 end (reception complete)
                    logger.info(f"[PERF_METRIC] 7_TTS_CHUNK_1_END_RECV: {time.time()}")

                    self.audio_manager.tts_first_packet_received = True

                if self.use_g1_audio and self.g1_audio_manager:
                    self.current_stream_id = self.g1_audio_manager.get_current_stream_id()
                    amplified_data = chunk
                    if self.audio_manager:
                        amplified_data = self.audio_manager._amplify_audio_data(chunk, multiplier=1.5)

                    # [PERF_METRIC] 8: robot speaker begin (G1)
                    if is_first_packet:
                        logger.info(f"[PERF_METRIC] 8_ROBOT_SPEAKER_BEGIN_G1: {time.time()}")

                    self.g1_audio_manager.play_stream(
                        "robot_speak",
                        self.current_stream_id,
                        amplified_data,
                        sample_rate=24000
                    )
                else:
                    # PC 模式: 将音频数据块放入队列
                    audio_array = np.frombuffer(chunk, dtype='int16')
                    self.audio_queue.put(audio_array)

            if not (self.audio_manager and self.audio_manager.get_interrupt_status()):
                logger.info("[TTS] WeChat synthesis queued for playback.")

        except Exception as e:  # pylint: disable=broad-except
            logger.error(f"Error in synthesize_and_play: {e}")
            # TTS 出错时重置 is_speaking 状态
            if self.audio_manager:
                self.audio_manager.is_speaking = False
            import traceback
            traceback.print_exc()
