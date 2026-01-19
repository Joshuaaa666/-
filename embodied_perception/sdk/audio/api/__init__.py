"""API包初始化文件。

包含各种语音API的客户端和回调类，包括WeChat、DashScope和G1音频API。
"""

# WeChat API
try:
    from .wechat_api import WeChatASRCallback, WeChatTTSCallback, WECHAT_API_AVAILABLE
    from .wechat_asr_client import WechatASRClient
    from .wechat_tts_client import WechatTTSClient
except ImportError:
    WeChatASRCallback = None
    WeChatTTSCallback = None
    WechatASRClient = None
    WechatTTSClient = None
    WECHAT_API_AVAILABLE = False

# DashScope API
try:
    from .dashscope_api import DashScopeASRCallback, DashScopeTTSCallback, DASHSCOPE_API_AVAILABLE
except ImportError:
    DashScopeASRCallback = None
    DashScopeTTSCallback = None
    DASHSCOPE_API_AVAILABLE = False

# G1 Audio API
try:
    from .g1_audio_api import G1AudioManager, G1_AUDIO_AVAILABLE
except ImportError:
    G1AudioManager = None
    G1_AUDIO_AVAILABLE = False

# TRTC API
try:
    from .trtc_api import TRTCTTSCallback, TRTC_API_AVAILABLE
except ImportError:
    TRTCTTSCallback = None
    TRTC_API_AVAILABLE = False

__all__ = [
    'WeChatASRCallback', 'WeChatTTSCallback', 'WechatASRClient',
    'WechatTTSClient', 'WECHAT_API_AVAILABLE',
    'DashScopeASRCallback', 'DashScopeTTSCallback', 'DASHSCOPE_API_AVAILABLE',
    'G1AudioManager', 'G1_AUDIO_AVAILABLE',
    'TRTCTTSCallback', 'TRTC_API_AVAILABLE'
]
