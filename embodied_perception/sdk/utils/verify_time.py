import time
from email.utils import parsedate_to_datetime
import requests
from embodied_perception.common.utils.colored_logger import ColoredLogger


def get_network_time():
    """
    通过多个时间API获取当前网络时间（UTC时间戳）。
    """
    logger = ColoredLogger.get_logger(__name__)
    # 多个时间API端点，按优先级排序
    time_apis = [
        {
            'name': '百度',
            'url': 'https://www.baidu.com',
            'parser': lambda response: parsedate_to_datetime(response.headers['Date']).timestamp()
        }
    ]

    for api in time_apis:
        try:
            response = requests.head(api['url'], timeout=5)
            if 'Date' in response.headers:
                timestamp = api['parser'](response)
                return timestamp
        except Exception as e:  # pylint: disable=broad-except
            logger.error(f"从 {api['name']} 获取网络时间失败: {e}")
            continue
    return None


def verify_system_time():
    """
    校验系统时间与网络时间是否匹配。
    如果差异超过阈值，记录警告日志。
    """
    logger = ColoredLogger.get_logger(__name__)
    network_time = get_network_time()
    if network_time is None:
        return False
    system_time = time.time()
    time_diff = abs(network_time - system_time)
    threshold = 3600  # 时间差异阈值（秒）

    if time_diff > threshold:
        logger.error(f"警告: 系统时间与网络时间差异过大: {time_diff} 秒 (系统时间: {system_time}, 网络时间: {network_time})")
        return False
    return True


if __name__ == "__main__":
    verify_system_time()
