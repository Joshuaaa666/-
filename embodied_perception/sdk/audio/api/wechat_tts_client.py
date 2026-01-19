import json
import os
import random
import time
import urllib.request
from typing import Optional
from embodied_perception.common.utils.colored_logger import ColoredLogger
from embodied_perception.sdk.utils.socks5 import socks5_proxy


class WechatTTSClient:

    def __init__(self):

        self.logger = ColoredLogger.get_logger(__name__)
        # 从config.yaml加载WeChat配置
        try:
            from config.config_loader import config
            wechat_config = config.get_wechat_config()
            tts_cfg = wechat_config['tts']
            platform_config = config.get_platform_config()
        except Exception as e:  # pylint: disable=broad-except
            raise RuntimeError(f"无法加载WeChat TTS配置: {e}")

        self.biz_id = tts_cfg.get('biz_id') or os.getenv('WECHAT_TTS_BIZ_ID')
        if not self.biz_id:
            raise EnvironmentError("环境变量未设置 WECHAT_TTS_BIZ_ID")

        self.reg_id = tts_cfg.get('reg_id')
        self.url_base = tts_cfg.get('url_base')
        self.is_streaming = bool(tts_cfg.get('is_streaming'))
        self.max_polls = int(tts_cfg.get('max_polls', 200))
        self.poll_interval = float(tts_cfg.get('poll_interval', 1.0))
        self.output_dir = tts_cfg.get('output_dir')

        self.socks5_proxy_url = None
        if 'socks5_proxy' in platform_config:
            self.socks5_proxy_url = platform_config['socks5_proxy']
            self.logger.info(f"Wechat TTS Using socks5 proxy: {self.socks5_proxy_url}")

    def _get_url(self, function: str) -> str:

        return f'{self.url_base}/cgi-bin/wxvoicereco?cmd=68&function={function}'

    def _generate_task_id(self) -> str:
        return 'wxzlvc_' + ''.join(random.choice('0123456789abcdef') for _ in range(16))

    def _generate_user_id(self) -> str:
        return 'user_' + ''.join(random.choice('0123456789abcdef') for _ in range(16))

    def synthesize_to_file(self, text: str, output_file: Optional[str] = None) -> bool:

        if not text:
            self.logger.error('Error: Input text is empty')
            return False

        if output_file is None or len(str(output_file)) == 0:
            ts = time.strftime('%Y%m%d_%H%M%S')
            ext = 'pcm' if self.is_streaming else 'wav'
            base_dir = self.output_dir.strip() if isinstance(self.output_dir, str) else ''
            if not base_dir:
                base_dir = os.getcwd()
            else:
                os.makedirs(base_dir, exist_ok=True)
            output_file = os.path.join(base_dir, f'tts_{ts}.{ext}')
        else:
            os.makedirs(os.path.dirname(output_file) or ".", exist_ok=True)
        task_id = self._generate_task_id()
        user_id = self._generate_user_id()

        post_params = {
            'biz_id': self.biz_id,
            'task_id': task_id,
            'user_id': user_id,
            'reg_id': self.reg_id,
            'text': text,
            'is_streaming': self.is_streaming,
        }
        post_str = json.dumps(post_params)
        post_data = post_str.encode('utf-8')

        try:
            request = urllib.request.Request(self._get_url('submit'), post_data)
            with socks5_proxy(self.socks5_proxy_url):
                response = urllib.request.urlopen(request, timeout=300).read()
            j = json.loads(response)
            ret = j.get('ret', -1)
            if ret != 0:
                self.logger.error(f'Error: Submit failed with ret={ret}')
                return False

            poll_params = {'biz_id': self.biz_id, 'task_id': task_id}
            poll_str = json.dumps(poll_params)

            pcm_total_data = b''
            first_chunk_written = False
            tmp_files = []

            for x in range(1, self.max_polls + 1):  # pylint: disable=unused-variable
                time.sleep(self.poll_interval)
                self.logger.info(f'Poll #{x}')
                request = urllib.request.Request(self._get_url('poll'), poll_str.encode('utf-8'))
                with socks5_proxy(self.socks5_proxy_url):
                    response = urllib.request.urlopen(request, timeout=300).read()
                res = response.split(b'\x00', 1)

                try:
                    jresp = json.loads(res[0])
                    if jresp.get('ret', -1) != 0:
                        self.logger.error(f'Error: Poll failed with ret={jresp.get("ret")}')
                        return False

                    speech_data = res[1] if len(res) > 1 else b''

                    if len(speech_data) > 0:
                        if self.is_streaming:
                            pcm_total_data += speech_data
                        else:
                            # Write each chunk to a temporary numbered file
                            idx = jresp.get("speech_idx", x)
                            ext = 'wav'
                            tmp_path = f'{output_file}.part{idx}.{ext}'
                            with open(tmp_path, 'wb') as fout:
                                fout.write(speech_data)
                            tmp_files.append(tmp_path)

                            if not first_chunk_written:
                                with open(output_file, 'wb') as fout:
                                    fout.write(speech_data)
                                first_chunk_written = True

                    if jresp.get('is_complete', False):
                        break

                except json.JSONDecodeError:
                    self.logger.error(f'Error code: {res[0]}')
                    return False

            if self.is_streaming and pcm_total_data:
                with open(output_file, 'wb') as fout:
                    fout.write(pcm_total_data)

            self.logger.info(f'TTS synthesis completed, ouput file dir: {output_file}')
            return True

        except Exception as e:  # pylint: disable=broad-except
            self.logger.error(f'Error {e}')
            return False


    def synthesize_to_stream(self, text: str):

        if not text:
            self.logger.info('Input text is empty')
            return
        task_id = self._generate_task_id()
        user_id = self._generate_user_id()
        post_params = {
            'biz_id': self.biz_id,
            'task_id': task_id,
            'user_id': user_id,
            'reg_id': self.reg_id,
            'text': text,
            'is_streaming': self.is_streaming,
        }
        post_str = json.dumps(post_params)
        post_data = post_str.encode('utf-8')

        try:
            request = urllib.request.Request(self._get_url('submit'), post_data)
            with socks5_proxy(self.socks5_proxy_url):
                response = urllib.request.urlopen(request, timeout=300).read()
            j = json.loads(response)
            ret = j.get('ret', -1)
            if ret != 0:
                self.logger.error(f'Error: Submit failed with ret={ret}')
                return

            poll_params = {'biz_id': self.biz_id, 'task_id': task_id}
            poll_str = json.dumps(poll_params)

            for x in range(1, self.max_polls + 1):  # pylint: disable=unused-variable
                time.sleep(self.poll_interval)
                request = urllib.request.Request(self._get_url('poll'), poll_str.encode('utf-8'))
                with socks5_proxy(self.socks5_proxy_url):
                    response = urllib.request.urlopen(request, timeout=300).read()
                res = response.split(b'\x00', 1)

                try:
                    jresp = json.loads(res[0])
                    if jresp.get('ret', -1) != 0:
                        self.logger.error(f'Error: Poll failed with ret={jresp.get("ret")}')
                        return

                    speech_data = res[1] if len(res) > 1 else b''
                    if speech_data:
                        yield speech_data

                    if jresp.get('is_complete', False):
                        break

                except json.JSONDecodeError:
                    self.logger.error(f'Error code: {res[0]}')
                    return
        except Exception as e:  # pylint: disable=broad-except
            self.logger.error(f'Error {e}')
            return


def main():

    import sys
    import os
    import time
    from statistics import mean, stdev

    script_dir = os.path.dirname(os.path.abspath(__file__))
    sys.path.append(os.path.dirname(script_dir))

    test_iterations = 50
    input_text = "这是一个性能测试。"
    time_costs = []

    print("=" * 60)
    print(f"  测试次数: {test_iterations}")
    print(f"  测试文本: '{input_text}'")
    print("=" * 60)

    for i in range(test_iterations):
        client = WechatTTSClient()
        client.is_streaming = True

        start_time = time.time()

        audio_stream = client.synthesize_to_stream(input_text)

        first_chunk_received_time = None
        try:

            first_chunk = next(audio_stream)
            if first_chunk:
                first_chunk_received_time = time.time()

            for _ in audio_stream:
                pass
        except StopIteration:
            print(f"\n[测试 {i + 1}/{test_iterations}]")
            print("error: 音频流为空")
            continue

        if first_chunk_received_time:
            time_to_first_byte = first_chunk_received_time - start_time
            time_costs.append(time_to_first_byte)
            print(f"\n[测试 {i + 1}/{test_iterations}]")
            print(f"  接收到首包耗时: {time_to_first_byte * 1000:.2f} ms")
        else:
            print(f"\n[测试 {i + 1}/{test_iterations}]")
            print("error:没接收到数据")

        if i < test_iterations - 1:
            time.sleep(0.5)


    print("\n" + "=" * 60)
    print("性能统计 (首包耗时):")
    if time_costs:
        print(f"  成功次数: {len(time_costs)}/{test_iterations}")
        print(f"  平均耗时: {mean(time_costs) * 1000:.2f} ms")
        if len(time_costs) > 1:
            print(f"  标准差: {stdev(time_costs) * 1000:.2f} ms")
        print(f"  最小耗时: {min(time_costs) * 1000:.2f} ms")
        print(f"  最大耗时: {max(time_costs) * 1000:.2f} ms")
    else:
        print("  error: no successful tests")
    print("=" * 60)


if __name__ == "__main__":
    main()
