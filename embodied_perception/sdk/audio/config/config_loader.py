import os
from typing import Dict, Any
import yaml
from embodied_perception.common.utils.colored_logger import ColoredLogger


logger = ColoredLogger.get_logger(__name__)


try:
    from embodied_perception.sdk.utils.retrieve_robot_id import retrieve_robot_id
    _RETRIEVE_ROBOT_ID_AVAILABLE = True
except Exception as e:  # pylint: disable=broad-except
    logger.error(f"⚠️ 无法导入retrieve_robot_id模块，跳过自动获取robot_id: {e}")
    _RETRIEVE_ROBOT_ID_AVAILABLE = False


class ConfigLoader:
    """配置加载器，从YAML文件加载配置"""

    def __init__(self, audio_config_file: str = None, platform_config_file: str = None):
        """
        初始化配置加载器

        Args:
            audio_config_file: 音频配置文件路径，默认为当前目录下的audio_config.yaml
            platform_config_file: 平台配置文件路径，默认为当前目录下的platform_config.yaml
        """
        # 获取当前文件所在目录
        current_dir = os.path.dirname(os.path.abspath(__file__))

        if audio_config_file is None:
            audio_config_file = os.path.join(current_dir, 'audio_config.yaml')

        if platform_config_file is None:
            platform_config_file = os.path.join(current_dir, 'platform_config.yaml')

        self.audio_config_file = audio_config_file
        self.platform_config_file = platform_config_file
        self.audio_config = {}
        self.platform_config = {}
        self.load_configs()

    def load_configs(self):
        """加载配置文件"""
        # 加载音频配置
        if not os.path.exists(self.audio_config_file):
            raise FileNotFoundError(f"音频配置文件不存在: {self.audio_config_file}")

        # 加载平台配置
        if not os.path.exists(self.platform_config_file):
            raise FileNotFoundError(f"平台配置文件不存在: {self.platform_config_file}")

        try:
            # 加载音频配置
            with open(self.audio_config_file, 'r', encoding='utf-8') as f:
                self.audio_config = yaml.safe_load(f)

            if not self.audio_config:
                raise ValueError("音频配置文件为空或格式错误")

            # 加载平台配置
            with open(self.platform_config_file, 'r', encoding='utf-8') as f:
                self.platform_config = yaml.safe_load(f)

            if not self.platform_config:
                raise ValueError("平台配置文件为空或格式错误")

            # print(f"Loading audio config file: {self.audio_config_file}")
            # print(f"Loading platform config file: {self.platform_config_file}")

            # 从client_config.yaml覆盖音频设置
            self._load_client_config_overrides()

            # 统一自动获取robot_id
            self._ensure_robot_id()

            # 验证配置
            self._validate_configs()

        except yaml.YAMLError as e:
            raise ValueError(f"YAML格式错误: {e}")
        except Exception as e:  # pylint: disable=broad-except
            raise RuntimeError(f"加载配置文件失败: {e}")

    def _load_client_config_overrides(self):
        """从client_config.yaml加载音频配置覆盖"""
        try:
            current_dir = os.path.dirname(os.path.abspath(__file__))
            client_config_path = os.path.join(current_dir, '../../client_configs/client_config.yaml')
            client_config_path = os.path.normpath(client_config_path)

            if os.path.exists(client_config_path):
                with open(client_config_path, 'r', encoding='utf-8') as f:
                    client_config = yaml.safe_load(f)

                if client_config:
                    # 覆盖音频API设置
                    if 'audio_api' in client_config:
                        self.audio_config['audio']['api'] = client_config['audio_api']

                    # 覆盖G1音频设置
                    if 'use_g1_audio' in client_config:
                        self.audio_config['audio']['use_g1_audio'] = client_config['use_g1_audio']

                    # 使用client_config中的cloud_algo_token作为平台连接的api_key
                    if 'cloud_algo_token' in client_config:
                        self.platform_config['platform']['api_key'] = client_config['cloud_algo_token']
                        logger.info("✅ 使用client_config中的cloud_algo_token作为平台连接token")
                    if 'socks5_proxy' in client_config and len(client_config['socks5_proxy']) > 0:
                        self.platform_config['platform']['socks5_proxy'] = client_config['socks5_proxy']
                        logger.info("✅ 使用client_config中的socks5_proxy")

            else:
                logger.info(f"⚠️ client_config.yaml未找到，跳过覆盖: {client_config_path}")

        except Exception as e:  # pylint: disable=broad-except
            logger.error(f"⚠️ 加载client_config.yaml时出错，使用默认音频配置: {e}")

    def _ensure_robot_id(self):
        """统一自动获取robot_id"""
        try:
            platform = self.platform_config.get('platform', {})
            if not platform:
                return

            # 统一自动获取robot_id，不再依赖配置文件中的值
            if not _RETRIEVE_ROBOT_ID_AVAILABLE:
                logger.warning("⚠️ retrieve_robot_id模块不可用，使用默认robot_id")
                platform['robot_id'] = 'default_robot'
                return

            # 读取client_config.yaml
            current_dir = os.path.dirname(os.path.abspath(__file__))
            client_config_path = os.path.join(current_dir, '../../client_configs/client_config.yaml')
            client_config_path = os.path.normpath(client_config_path)

            if not os.path.exists(client_config_path):
                logger.warning(f"⚠️ 未找到client_config.yaml，使用默认robot_id: {client_config_path}")
                platform['robot_id'] = 'default_robot'
                return

            with open(client_config_path, 'r', encoding='utf-8') as f:
                client_config = yaml.safe_load(f)

            if not client_config:
                logger.warning("⚠️ client_config.yaml内容为空，使用默认robot_id")
                platform['robot_id'] = 'default_robot'
                return

            # 调用云端获取device_id作为robot_id
            response_dict, status_code = retrieve_robot_id(client_config)
            if status_code == 0 and response_dict:
                robot_id = response_dict.get('device_id', '')
                if robot_id:
                    platform['robot_id'] = robot_id
                    logger.warning(f"✅ 自动获取robot_id: {robot_id}")
                else:
                    logger.warning("⚠️ 获取到的device_id为空，使用默认robot_id")
                    platform['robot_id'] = 'default_robot'
            else:
                logger.error(f"⚠️ 获取robot_id失败，状态码: {status_code}，使用默认robot_id")
                platform['robot_id'] = 'default_robot'
        except Exception as e:  # pylint: disable=broad-except
            logger.error(f"⚠️ 自动获取robot_id时发生异常: {e}，使用默认robot_id")
            platform = self.platform_config.get('platform', {})
            platform['robot_id'] = 'default_robot'

    def _validate_configs(self):
        """验证配置文件的必要字段"""
        # 验证音频配置
        required_audio_sections = ['audio', 'recording']
        for section in required_audio_sections:
            if section not in self.audio_config:
                raise ValueError(f"音频配置文件缺少必要部分: {section}")

        # 验证平台配置
        if 'platform' not in self.platform_config:
            raise ValueError("平台配置文件缺少必要部分: platform")

        # 验证平台配置字段
        platform_config = self.platform_config['platform']
        required_platform_fields = ['server_url', 'client_role', 'server_role', 'robot_id']
        for field in required_platform_fields:
            if field not in platform_config:
                raise ValueError(f"平台配置缺少必要字段: {field}")

        # 验证api_key是否已从client_config加载
        if 'api_key' not in platform_config:
            raise ValueError("平台配置缺少api_key，请检查client_config.yaml中是否有cloud_algo_token")

        # 验证音频配置字段
        audio_config = self.audio_config['audio']
        if 'api' not in audio_config:
            raise ValueError("音频配置缺少API类型")

        api_type = audio_config['api']
        if api_type not in ['wechat', 'dashscope', 'trtc']:
            raise ValueError(f"不支持的音频API类型: {api_type}")

        # 验证对应API的配置存在
        if api_type == 'wechat' and 'wechat' not in audio_config:
            raise ValueError("选择WeChat API但缺少WeChat配置")
        if api_type == 'dashscope' and 'dashscope' not in audio_config:
            raise ValueError("选择DashScope API但缺少DashScope配置")
        if api_type == 'trtc' and 'trtc' not in audio_config:
            raise ValueError("选择TRTC API但缺少TRTC配置")

    def get_platform_config(self) -> Dict[str, Any]:
        """获取平台配置"""
        return self.platform_config['platform']

    def get_robot_id(self) -> str:
        """获取robot_id（统一接口）"""
        platform_config = self.get_platform_config()
        return platform_config.get('robot_id', 'default_robot')

    def get_audio_config(self) -> Dict[str, Any]:
        """获取音频配置"""
        return self.audio_config['audio']

    def get_recording_config(self) -> Dict[str, Any]:
        """获取录音配置"""
        return self.audio_config['recording']

    def get_wechat_config(self) -> Dict[str, Any]:
        """获取WeChat API配置"""
        audio_config = self.get_audio_config()
        if 'wechat' not in audio_config:
            raise ValueError("WeChat配置不存在")
        return audio_config['wechat']

    def get_dashscope_config(self) -> Dict[str, Any]:
        """获取DashScope API配置"""
        audio_config = self.get_audio_config()
        if 'dashscope' not in audio_config:
            raise ValueError("DashScope配置不存在")
        return audio_config['dashscope']

    def get_trtc_config(self) -> Dict[str, Any]:
        """获取TRTC API配置"""
        audio_config = self.get_audio_config()
        if 'trtc' not in audio_config:
            raise ValueError("TRTC配置不存在")
        return audio_config['trtc']

    def print_config(self):
        """打印当前配置概览"""
        platform_config = self.get_platform_config()
        audio_config = self.get_audio_config()
        recording_config = self.get_recording_config()

        logger.info("Current configuration:")
        logger.info("----------------------------------------")
        logger.info(f"Platform server: {platform_config['server_url']}")
        logger.info(f"Audio API: {audio_config['api']}")
        logger.info(f"Audio output: {'G1 robot' if audio_config.get('use_g1_audio', False) else 'PC'} speaker")
        logger.info(f"Sample rate: {recording_config['sample_rate']}Hz")
        logger.info("----------------------------------------")


# 创建全局配置实例
config = ConfigLoader()
