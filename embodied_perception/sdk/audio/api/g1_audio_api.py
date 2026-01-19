"""
G1 Audio API 模块
封装G1机器人的音频功能
"""
from embodied_perception.common.utils.colored_logger import ColoredLogger
from scipy import signal
import numpy as np


logger = ColoredLogger.get_logger(__name__)


# G1 音频系统导入
try:
    from unitree_sdk2py.core.channel import ChannelFactoryInitialize
    from unitree_sdk2py.g1.audio.g1_audio_client import AudioClient
    G1_AUDIO_AVAILABLE = True
    logger.info("✅ G1 SDK 导入成功")
except Exception as e:  # pylint: disable=broad-except
    logger.warning(f"❌ G1 SDK 导入失败: {e}")
    logger.warning("如果你想使用G1自带的音频输出功能, 请将Unitree SDK的路径加入PYTHONPATH中")
    AudioClient = None  # pylint: disable=invalid-name
    ChannelFactoryInitialize = None  # pylint: disable=invalid-name
    G1_AUDIO_AVAILABLE = False


class G1AudioManager:
    """G1音频管理器"""

    def __init__(self, volume=300):
        """
        初始化G1音频管理器

        Args:
            volume: 音量设置 (默认300)
        """
        self.audio_client = None
        self.volume = volume
        self.stream_id = 1

        if G1_AUDIO_AVAILABLE:
            self._initialize()
        else:
            logger.warning("❌ G1 SDK不可用")

    def _initialize(self):
        """初始化G1音频系统"""
        try:
            logger.info("🔊 初始化G1音频系统...")
            # 初始化 Unitree SDK
            ChannelFactoryInitialize(0)

            # 初始化音频客户端
            self.audio_client = AudioClient()
            self.audio_client.SetTimeout(10.0)
            self.audio_client.Init()

            # 设置音量
            self.audio_client.SetVolume(self.volume)
            logger.info(f"🔊 G1音频系统初始化成功, 音量: {self.audio_client.GetVolume()}")

        except Exception as e:  # pylint: disable=broad-except
            logger.error(f"❌ G1音频系统初始化失败: {e}")
            self.audio_client = None
            raise

    def is_available(self) -> bool:
        """检查G1音频是否可用"""
        return G1_AUDIO_AVAILABLE and self.audio_client is not None


    def play_stream(self, channel: str, stream_id: str, audio_data: bytes, sample_rate: int):
        """
        播放音频流

        Args:
            channel: 音频通道
            stream_id: 流ID
            audio_data: 音频数据（16-bit PCM）
            sample_rate: 当前音频数据的采样率（Hz）
        """
        if not self.audio_client or not audio_data:
            return

        try:
            if len(audio_data) % 2 != 0:
                audio_data = audio_data[:-1]
            if len(audio_data) < 2:
                logger.warning("PCM 数据过短，跳过播放。")
                return

            # bytes -> int16
            pcm_samples = np.frombuffer(audio_data, dtype=np.int16)

            # 非16kHz时重采样为 16kHz
            if sample_rate != 16000:
                target_rate = 16000
                num_target_samples = int(len(pcm_samples) * target_rate / sample_rate)
                pcm_samples = signal.resample(pcm_samples, num_target_samples).astype(np.int16)

            pcm_data_16k_bytes = pcm_samples.tobytes()
            if pcm_data_16k_bytes:
                logger.debug(f"正在播放 {len(pcm_data_16k_bytes)} bytes的音频 (原本: {sample_rate}Hz → 16kHz)")
                self.audio_client.PlayStream(channel, stream_id, pcm_data_16k_bytes)
            else:
                logger.warning("重采样后的音频数据为空，跳过")

        except Exception as e:  # pylint: disable=broad-except
            logger.error(f"播放G1音频失败: {e}")


    def stop_stream(self, channel: str, stream_id: str):
        """
        停止音频流

        Args:
            channel: 音频通道
            stream_id: 流ID
        """
        if self.audio_client:
            self.audio_client.StopStream(channel, stream_id)

    def set_volume(self, volume: int):
        """
        设置音量

        Args:
            volume: 音量值
        """
        self.volume = volume
        if self.audio_client:
            self.audio_client.SetVolume(volume)

    def get_volume(self) -> int:
        """获取当前音量"""
        if self.audio_client:
            return self.audio_client.GetVolume()
        return 0

    def get_next_stream_id(self) -> str:
        """获取下一个流ID"""
        self.stream_id += 1
        return str(self.stream_id)

    def get_current_stream_id(self) -> str:
        """获取当前流ID (不递增)"""
        return str(self.stream_id)

    def cleanup(self):
        """清理资源"""
        if self.audio_client:
            try:
                logger.info("🔊 清理G1音频资源...")
                self.audio_client = None
            except Exception as e:  # pylint: disable=broad-except
                logger.error(f"❌ 清理G1音频资源时出错: {e}")
