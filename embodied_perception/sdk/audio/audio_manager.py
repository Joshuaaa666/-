"""
音频管理器 - 支持PC和G1播放模式
"""

import os
import struct
import time
import numpy as np
import sounddevice as sd
from embodied_perception.common.utils.colored_logger import ColoredLogger


logger = ColoredLogger.get_logger(__name__)


try:
    import sys
    current_dir = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, current_dir)
    from config.config_loader import config
    CONFIG_AVAILABLE = True
except ImportError:
    CONFIG_AVAILABLE = False

try:
    from api.g1_audio_api import G1AudioManager, G1_AUDIO_AVAILABLE
except ImportError:
    G1AudioManager = None
    G1_AUDIO_AVAILABLE = False


class AudioManager:

    def __init__(self, use_g1_audio: bool = None):
        if CONFIG_AVAILABLE:
            audio_config = config.get_audio_config()
            self.use_g1_audio = (use_g1_audio if use_g1_audio is not None
                                else audio_config['use_g1_audio'])
        else:
            self.use_g1_audio = (use_g1_audio if use_g1_audio is not None
                                else os.getenv('USE_G1_AUDIO', 'false').lower() == 'true')

        self.g1_audio_manager = None
        if self.use_g1_audio:
            if G1_AUDIO_AVAILABLE:
                try:
                    self.g1_audio_manager = G1AudioManager()
                except Exception as e:  # pylint: disable=broad-except
                    logger.warning(f"G1音频初始化失败，回退PC: {e}")
                    self.use_g1_audio = False
            else:
                logger.warning("G1 SDK不可用，使用PC音频")
                self.use_g1_audio = False

        self.pc_audio_stream = None
        self.pc_audio_sample_rate = None
        self.is_speaking = False
        self.first_packet_time = None
        self.session_start_time = None

    def _amplify_audio_data(self, audio_data: bytes, multiplier: float = 1.5) -> bytes:
        try:
            audio_samples = list(struct.unpack(f'<{len(audio_data) // 2}h', audio_data))
            amplified_samples = []
            for sample in audio_samples:
                amplified = int(sample * multiplier)
                amplified = max(-32768, min(32767, amplified))
                amplified_samples.append(amplified)
            return struct.pack(f'<{len(amplified_samples)}h', *amplified_samples)
        except Exception as e:  # pylint: disable=broad-except
            logger.error(f"❌ 音频放大失败: {e}")
            return audio_data

    def start_session(self):
        self.is_speaking = False
        self.first_packet_time = None
        self.session_start_time = time.time()

    def play(self, audio_data: bytes, sample_rate: int = 24000):
        if self.first_packet_time is None:
            self.first_packet_time = time.time()
            if self.session_start_time:
                first_packet_duration = self.first_packet_time - self.session_start_time
                logger.info(f"[First packet duration]: {first_packet_duration:.3f}s")
            self.is_speaking = True

        if self.use_g1_audio:
            self._play_g1(audio_data, sample_rate)
        else:
            self._play_pc(audio_data, sample_rate)

    def _play_pc(self, audio_data: bytes, sample_rate: int):
        try:
            need_create = (self.pc_audio_stream is None or
                          self.pc_audio_sample_rate != sample_rate)

            if need_create:
                if self.pc_audio_stream:
                    try:
                        if getattr(self.pc_audio_stream, "active", False):
                            self.pc_audio_stream.stop()
                        self.pc_audio_stream.close()
                    except Exception:  # pylint: disable=broad-except
                        pass

                self.pc_audio_stream = sd.OutputStream(
                    samplerate=sample_rate,
                    channels=1,
                    dtype='int16'
                )
                self.pc_audio_stream.start()
                self.pc_audio_sample_rate = sample_rate

            stream_active = self.pc_audio_stream.active if self.pc_audio_stream else False
            if not stream_active and self.pc_audio_stream:
                self.pc_audio_stream.start()
                stream_active = self.pc_audio_stream.active

            if self.pc_audio_stream and stream_active:
                audio_array = np.frombuffer(audio_data, dtype='int16')
                chunk_size = 1024
                for i in range(0, len(audio_array), chunk_size):
                    if not self.is_speaking:
                        break
                    chunk = audio_array[i:i + chunk_size]
                    self.pc_audio_stream.write(chunk)

        except Exception as e:  # pylint: disable=broad-except
            logger.error(f"❌ PC音频播放失败: {e}")

    def _play_g1(self, audio_data: bytes, sample_rate: int):
        if not self.g1_audio_manager:
            return

        try:
            amplified_data = self._amplify_audio_data(audio_data, multiplier=1.5)
            stream_id = self.g1_audio_manager.get_current_stream_id()
            logger.info(f"🤖 [G1] stream_id: {stream_id}")
            chunk_size = 1024 * 2
            for i in range(0, len(amplified_data), chunk_size):
                if not self.is_speaking:
                    break
                chunk = amplified_data[i:i + chunk_size]
                self.g1_audio_manager.play_stream(
                    "robot_speak",
                    stream_id,
                    chunk,
                    sample_rate=sample_rate
                )
                # G1播放：给设备一点时间开始播放最后一段音频
                if i + chunk_size >= len(amplified_data):
                    time.sleep(1)  # 最后一段音频给0.5s缓冲时间
        except Exception as e:  # pylint: disable=broad-except
            logger.error(f"❌ G1音频播放失败: {e}")

    def stop(self):
        self.is_speaking = False
        self.first_packet_time = None
        self.session_start_time = None

        if self.use_g1_audio:
            if self.g1_audio_manager:
                stream_id = self.g1_audio_manager.get_current_stream_id()
                if stream_id != "0":
                    self.g1_audio_manager.stop_stream("robot_speak", stream_id)
                    self.g1_audio_manager.get_next_stream_id()
        else:
            if self.pc_audio_stream:
                try:
                    # 等待写入循环收尾，避免与关闭并发
                    for _ in range(30):  # 最多等待约0.3秒
                        if not getattr(self.pc_audio_stream, "active", False):
                            break
                        time.sleep(0.01)
                    # 给写入循环一个切换周期，避免并发关闭
                    time.sleep(0.01)
                    if getattr(self.pc_audio_stream, "active", False):
                        self.pc_audio_stream.stop()
                    self.pc_audio_stream.close()
                except Exception as e:  # pylint: disable=broad-except
                    logger.error(f"❌ 关闭PC音频流失败: {e}")
                self.pc_audio_stream = None
                self.pc_audio_sample_rate = None

    def is_playing(self) -> bool:
        return self.is_speaking

    def set_playback_finished(self):
        if self.is_speaking:
            self.is_speaking = False

    def cleanup(self):
        if self.pc_audio_stream:
            try:
                if getattr(self.pc_audio_stream, "active", False):
                    self.pc_audio_stream.stop()
                self.pc_audio_stream.close()
            except Exception as e:  # pylint: disable=broad-except
                logger.error(f"❌ 清理PC音频流失败: {e}")
            self.pc_audio_stream = None

        if self.g1_audio_manager:
            self.g1_audio_manager.cleanup()
            self.g1_audio_manager = None
        self.is_speaking = False
