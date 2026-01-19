import json
import os
import queue
import re
import threading
import time
import uuid
from urllib.parse import urlparse
from embodied_perception.common.utils.colored_logger import ColoredLogger
from embodied_perception.sdk.utils.socks5 import urllib_request_urlopen_socks5


class WechatASRClient:

    def __init__(self, result_callback=None):

        self.logger = ColoredLogger.get_logger(__name__)
        # 从config.yaml加载WeChat配置
        try:
            from config.config_loader import config
            wechat_config = config.get_wechat_config()
            asr_config = wechat_config['asr']
            audio_proc_config = config.get_audio_config()['processing']
            platform_config = config.get_platform_config()
        except Exception as e:  # pylint: disable=broad-except
            raise RuntimeError(f"无法加载WeChat ASR配置: {e}")

        self.appid = asr_config['appid'] or os.getenv('WECHAT_ASR_APPID')
        if not self.appid:
            raise EnvironmentError("环境变量未设置 WECHAT_ASR_APPID")

        self.socks5_proxy_host = None
        self.socks5_proxy_port = None
        if 'socks5_proxy' in platform_config:
            parsed = urlparse(platform_config['socks5_proxy'])
            self.socks5_proxy_host = parsed.hostname
            self.socks5_proxy_port = parsed.port
            self.logger.info("Wechat ASR using socks5 proxy")

        self.uri_base = asr_config['uri_base']
        self.stream_chunk_size = asr_config['stream_chunk_size']
        self.request_timeout = asr_config['request_timeout']
        self.max_retries = asr_config['max_retries']
        self.retry_delay = asr_config['retry_delay']

        self.adapt_words = asr_config.get('adapt_words', '')

        self.samples_per_sec = audio_proc_config['samples_per_sec']
        self.bits_per_sample = audio_proc_config['bits_per_sample']
        self.voice_file_type = audio_proc_config['voice_file_type']
        self.voice_encode_type = audio_proc_config['voice_encode_type']
        self.max_result_count = audio_proc_config['max_result_count']
        self.result_type = audio_proc_config['result_type']
        self.vr_domain = audio_proc_config['vr_domain']

        self.result_callback = result_callback

        self._reset_stream_state()

    def _reset_stream_state(self):

        self.uri = ""
        self.req_id = ""
        self.audio_queue = queue.Queue()
        self.is_processing = False
        self.processing_thread = None
        self.final_result = ""
        self.offset = 0
        self.pending_buffer = bytearray()

    def start_stream(self):

        self._reset_stream_state()
        self.req_id = str(uuid.uuid1())
        self.uri = f"{self.uri_base}{self.req_id}{int(time.time())}&vocab_id=md5&appid={self.appid}"

        self.is_processing = True
        self.processing_thread = threading.Thread(target=self._process_audio_queue)
        self.processing_thread.daemon = True
        self.processing_thread.start()
        # print("已启动，等待音频数据...")

    def send_chunk(self, chunk: bytes):

        if not self.is_processing:
            self.logger.info("未启动。请先调用 start_stream()")
            return
        self.audio_queue.put(chunk)

    def end_stream(self) -> str:
        if not self.is_processing:
            return self.final_result

        self.audio_queue.put(None)

        if self.processing_thread and self.processing_thread.is_alive():
            self.processing_thread.join(timeout=8.0)

        self.is_processing = False
        return self.final_result

    def _process_audio_queue(self):
        buffer = bytearray()

        while True:
            try:
                chunk = self.audio_queue.get(timeout=2.0)
            except queue.Empty:
                if not self.is_processing:
                    break
                continue
            except Exception as e:  # pylint: disable=broad-except
                self.logger.error(f"处理线程出错: {e}")
                break

            if chunk is None:
                if len(buffer) > 0:
                    to_send = bytes(buffer)
                    self._send_chunk(to_send, is_end=1)
                    self.offset += len(to_send)
                    buffer.clear()
                else:
                    # print(f" 发送一个空尾包")
                    self._send_chunk(b"", is_end=1)
                break

            buffer.extend(chunk)
            while len(buffer) >= self.stream_chunk_size:
                to_send = bytes(buffer[:self.stream_chunk_size])
                del buffer[:self.stream_chunk_size]
                self._send_chunk(to_send, is_end=0)
                self.offset += len(to_send)

    def _send_chunk(self, chunk: bytes, is_end: int):

        chunk_len = len(chunk)
        cont_res_value = 0 if is_end == 1 else 1

        # http基础参数，用utf8
        base_data = (
            f"{chr(3)}"
            f"appid={self.appid}"
            f"&vr_domain={self.vr_domain}"
            f"&max_result_count={self.max_result_count}"
            f"&timestamp={int(time.time())}"
            f"&seq={self.offset}"
            f"&len={chunk_len}"
            f"&samples_per_sec={self.samples_per_sec}"
            f"&bits_per_sample={self.bits_per_sample}"
            f"&voice_file_type={self.voice_file_type}"
            f"&voice_encode_type={self.voice_encode_type}"
            f"&result_type={self.result_type}"
            f"&end={is_end}"
            f"&cont_res={cont_res_value}"
        )
        base_bytes = base_data.encode('utf-8')

        # adapt_words仅在seq==0 时发送，用GBK
        adapt_bytes = b""
        if self.offset == 0 and self.adapt_words and self.adapt_words.strip():
            validated_words = self._validate_adapt_words(self.adapt_words)
            if validated_words:
                adapt_bytes = "&adapt_words=".encode('utf-8') + validated_words.encode('gbk')

        post_bytes = base_bytes + adapt_bytes + b"\x00" + chunk

        try:
            response = self._send_request(self.uri, post_bytes)
            if response:
                self._process_response(response)
        except Exception as e:  # pylint: disable=broad-except
            self.logger.error(f"发送数据时出错: {e}")

    def _validate_adapt_words(self, adapt_words: str) -> str:

        if not adapt_words or not adapt_words.strip():
            return ""

        lines = adapt_words.strip().splitlines()
        validated_lines = []

        for line in lines:
            line = line.strip()
            if not line:
                continue

            if '#' in line:
                parts = line.split('#', 1)
                if len(parts) != 2:
                    self.logger.info(f"热词格式错误，跳过: {line}")
                    continue
                word, weight_str = parts
                word = word.strip()
                weight_str = weight_str.strip()

                if not word:
                    self.logger.info(f"热词为空，跳过: {line}")
                    continue

                try:
                    weight = int(weight_str)
                    if not (1 <= weight <= 11):
                        self.logger.info(f"权重超出[1,11]，使用默认权重1: {line}")
                        weight = 1
                except ValueError:
                    self.logger.error(f"权重格式错误，使用默认权重1: {line}")
                    weight = 1

                validated_line = f"{word}#{weight}"
            else:
                word = line.strip()
                if not word:
                    continue
                validated_line = f"{word}#1"

            try:
                gbk_bytes = validated_line.encode('gbk')
                if len(gbk_bytes) > 32:
                    self.logger.info(f"热词GBK编码超过32字节，跳过: {validated_line}")
                    continue
            except UnicodeEncodeError:
                self.logger.error(f"热词包含无法用GBK编码的字符，跳过: {validated_line}")
                continue

            validated_lines.append(validated_line)

        if len(validated_lines) > 20000:
            self.logger.info(f"热词数量超过20000条，只使用前20000条")
            validated_lines = validated_lines[:20000]

        if not validated_lines:
            self.logger.info("没有有效的热词")
            return ""

        self.logger.info(f"热词验证完成，共{len(validated_lines)}条有效热词")
        return '\n'.join(validated_lines)

    def _send_request(self, url, post_data):
        for _ in range(self.max_retries):
            try:
                response = urllib_request_urlopen_socks5(url, self.socks5_proxy_host, self.socks5_proxy_port, \
                    data=post_data, timeout=self.request_timeout).read()
                return response.decode('utf-8')
            except Exception as e:  # pylint: disable=broad-except
                self.logger.error(f"HTTP请求失败: {e}, 正在重试...")
                time.sleep(self.retry_delay)
        return None

    def _process_response(self, response_str: str):

        try:
            result_json = json.loads(response_str)
            if result_json.get('ret') == 0 and 'res' in result_json:
                sentences = result_json['res'].get('sentences', [])
                if sentences:
                    text = sentences[0].get('text', '')
                    if text:
                        # 后处理，去除文字之间的空格
                        text = re.sub(r'(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])', '', text)
                        self.final_result = text
                        # 如果设置了回调result_callback=print_result,就实时给出结果
                        if self.result_callback:
                            self.result_callback(text)
        except (json.JSONDecodeError, KeyError):
            pass


def main():

    import sys
    import wave
    from statistics import mean, stdev

    script_dir = os.path.dirname(os.path.abspath(__file__))
    sys.path.append(os.path.dirname(script_dir))

    wav_file = os.path.join(os.path.dirname(script_dir), "data", "nhxw.wav")
    if not os.path.exists(wav_file):
        print(f"wav文件不存在 {wav_file}")
        return

    test_iterations = 50

    results = []

    def result_callback(text):

        results.append(text)
        print(f"asr识别结果: {text}")


    with wave.open(wav_file, 'rb') as wf:
        sample_rate = wf.getframerate()
        n_channels = wf.getnchannels()
        sample_width = wf.getsampwidth()
        n_frames = wf.getnframes()
        duration = n_frames / sample_rate

        print(f"wav文件信息:")
        print(f"  采样率: {sample_rate} Hz")
        print(f"  声道数: {n_channels}")
        print(f"  采样位数: {sample_width * 8} bit")
        print(f"  时长: {duration:.2f} 秒")
        print(f"  总帧数: {n_frames}")
        print("-" * 60)


    time_costs = []

    for i in range(test_iterations):
        results.clear()
        client = WechatASRClient(result_callback=result_callback)

        start_time = time.time()

        with wave.open(wav_file, 'rb') as wf:
            audio_data = wf.readframes(n_frames)

        read_time = time.time()

        client.start_stream()
        chunk_size = client.stream_chunk_size
        offset = 0

        while offset < len(audio_data):
            chunk = audio_data[offset:offset + chunk_size]
            client.send_chunk(chunk)
            offset += chunk_size

        final_result = client.end_stream()  # pylint: disable=unused-variable
        end_time = time.time()
        total_cost = end_time - start_time
        process_cost = end_time - read_time
        read_cost = read_time - start_time
        time_costs.append(total_cost)

        print(f"\n[测试轮次 {i+1}/{test_iterations}]")
        print(f"  读取文件耗时: {read_cost*1000:.2f} ms")
        print(f"  识别处理耗时: {process_cost*1000:.2f} ms")
        print(f"  总耗时: {total_cost*1000:.2f} ms")
        print("-" * 60)


    print("\n" + "=" * 60)
    print("总体性能统计:")
    print(f"  测试次数: {test_iterations}")
    print(f"  平均耗时: {mean(time_costs)*1000:.2f} ms")
    if len(time_costs) > 1:
        print(f"  标准差: {stdev(time_costs)*1000:.2f} ms")
    print(f"  最小耗时: {min(time_costs)*1000:.2f} ms")
    print(f"  最大耗时: {max(time_costs)*1000:.2f} ms")
    print("=" * 60)


if __name__ == "__main__":
    main()
