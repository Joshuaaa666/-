import logging
logging.basicConfig(level=logging.INFO)
import argparse
import queue
import select
import threading
import time
from math import gcd
from typing import Optional, Callable, List
import numpy as np
try:
    from scipy.signal import resample_poly
except ImportError:
    resample_poly = None
import sounddevice as sd
from evdev import InputDevice, ecodes, list_devices
from embodied_perception.common.utils.colored_logger import ColoredLogger
from embodied_perception.sdk.audio.api.wechat_asr_client import WechatASRClient
from embodied_perception.sdk.audio.config.config_loader import config


logger = ColoredLogger.get_logger(__name__)

# wechat asr要求的最终采样率
TARGET_SAMPLE_RATE = 16000

# 默认的evdev (按下, 释放)
DEFAULT_EVDEV_CODES = '208,168'
DEFAULT_EVDEV_DEVICE_NAME = 'KST_vHMIC010 (AVRCP)'

# 自动设备查找的关键字优先级
# 优先查找虚拟设备pipewire等
VIRTUAL_DEVICE_KEYWORDS = [['pipewire'], ['pulse']]
# 如果找不到虚拟设备，则根据对讲机设备名称查找
PHYSICAL_DEVICE_KEYWORDS = [['KST'], ['bluez', 'headset']]


class PTTWeChatASR:


    def __init__(self, evdev_path: str, evdev_codes: str, device_id: int,
                 result_callback: Callable[[str], None],
                 ptt_press_callback: Callable[[], None],
                 save_pcm: Optional[str] = None, gain: float = 1.0):

        self.audio_cfg = config.get_audio_config()
        self.rec_cfg = config.get_recording_config()

        self.device_id = device_id
        self._set_sample_rate()

        self.channels = 1  # wechat asr仅需单声道
        self.dtype = np.int16
        self.chunk_size = int(self.rec_cfg.get('chunk_size', 8000))
        self.target_sample_rate = TARGET_SAMPLE_RATE

        # PTT配置
        self.evdev_path = evdev_path
        self.evdev_codes_str = evdev_codes
        self.result_callback = result_callback
        self.ptt_press_callback = ptt_press_callback


        self._audio_q: "queue.Queue[bytes]" = queue.Queue()
        self._recording = False
        self._stop_event = threading.Event()
        self._threads: list[threading.Thread] = []

        self._bytes_captured = 0
        self._bytes_sent = 0
        self._session_frames: list[bytes] = []
        self._save_pcm = save_pcm
        self._gain = max(0.1, float(gain))

        self.asr = WechatASRClient(result_callback=None)

    def _set_sample_rate(self):

        try:
            device_info = sd.query_devices(self.device_id)
            dev_name = device_info.get('name', '').lower()

            if 'pipewire' in dev_name or 'pulse' in dev_name:
                self.sample_rate = TARGET_SAMPLE_RATE
                logger.info(f"检测到虚拟设备'{device_info['name']}', 强制使用{TARGET_SAMPLE_RATE}Hz采样率以确保兼容性。")
            else:
                self.sample_rate = int(device_info['default_samplerate'])
                logger.info(f"检测到物理设备'{device_info['name']}', 将使用其默认采样率: {self.sample_rate}Hz")

        except Exception as e:  # pylint: disable=broad-except
            logger.warning(f"无法查询设备 {self.device_id} 的采样率 ({e})，将回退到默认值 {TARGET_SAMPLE_RATE}Hz")
            self.sample_rate = TARGET_SAMPLE_RATE

    def _on_result(self, text: str):
        if self.result_callback:
            self.result_callback(text)

    def _record_loop(self):
        def on_audio_callback(indata, frames, time_info, status):
            if not self._recording:
                return
            if status:
                logger.warning(f"音频callback状态: {status}")

            # 取第一通道的音频
            audio_data = indata[:, 0] if indata.ndim > 1 else indata
            self._audio_q.put(audio_data.tobytes())
            self._bytes_captured += audio_data.nbytes


        device_channels = 2
        blocksize = self.chunk_size // 2
        logger.info(f"音频流参数: 采样率={self.sample_rate}Hz, 请求通道数={device_channels}, 块大小={blocksize}")

        try:
            with sd.InputStream(
                device=self.device_id,
                samplerate=self.sample_rate,
                channels=device_channels,
                dtype='int16',
                blocksize=blocksize,
                callback=on_audio_callback,
                latency='low',
            ):
                logger.info("录音线程已启动")
                self._stop_event.wait()
        except Exception as e:  # pylint: disable=broad-except
            logger.error(f"录音线程异常: {e}")

    def _sender_loop(self):

        logger.info(f"发送线程已启动。目标采样率: {self.target_sample_rate}Hz")

        need_resample = self.sample_rate != self.target_sample_rate and resample_poly is not None
        if need_resample:
            g = gcd(self.target_sample_rate, self.sample_rate)
            up, down = self.target_sample_rate // g, self.sample_rate // g
            logger.info(f"启用重采样: {self.sample_rate}Hz -> {self.target_sample_rate}Hz (上采样:{up},下采样:{down})")
        else:
            logger.info("无需重采样")

        while not self._stop_event.is_set():
            try:
                chunk = self._audio_q.get(timeout=0.2)
            except queue.Empty:
                continue

            arr = np.frombuffer(chunk, dtype=np.int16)

            if need_resample:
                arr = resample_poly(arr, up=up, down=down)

            if self._gain != 1.0:
                arr = arr.astype(np.float32) * self._gain

            out_bytes = np.clip(arr, -32768, 32767).astype(np.int16).tobytes()

            self.asr.send_chunk(out_bytes)
            self._bytes_sent += len(out_bytes)
            if self._save_pcm and self._recording:
                self._session_frames.append(out_bytes)

    def _evdev_listener(self):

        logger.info(f"开始监听evdev设备: {self.evdev_path}")

        codes_list = [s.strip() for s in self.evdev_codes_str.split(',') if s.strip()]
        down_codes = {int(codes_list[0])} if codes_list else {ecodes.KEY_FASTFORWARD}
        up_codes = {int(codes_list[1])} if len(codes_list) > 1 else down_codes
        logger.info(f"PTT键码: 按下={down_codes}, 释放={up_codes}")

        dev = None
        while not self._stop_event.is_set():
            try:
                dev = InputDevice(self.evdev_path)
                logger.info(f"成功打开设备: {dev.path} - {dev.name}")
                dev.grab()

                while not self._stop_event.is_set():
                    r, _, _ = select.select([dev.fd], [], [], 0.5)
                    if not r:
                        continue

                    event = dev.read_one()
                    if event is None:
                        continue
                    if event.type != ecodes.EV_KEY:
                        continue

                    if event.code in down_codes and not self._recording:
                        self._start_session()
                    elif event.code in up_codes and self._recording:
                        self._end_session()

            except (FileNotFoundError, OSError) as e:
                logger.error(f"evdev设备错误: {e}, 1秒后重试...")
                if self._stop_event.is_set():
                    break
                time.sleep(1)
            except Exception as e:  # pylint: disable=broad-except
                logger.error(f"evdev监听发生未知错误: {e}, 1秒后重试...")
                if self._stop_event.is_set():
                    break
                time.sleep(1)
            finally:
                if dev:
                    try:
                        dev.ungrab()
                        dev.close()
                        logger.info(f"已释放evdev设备: {dev.path}")
                    except Exception as e:  # pylint: disable=broad-except
                        logger.warning(f"释放evdev设备 {dev.path} 时出错: {e}")
                    dev = None

    def _start_session(self):
        if self.ptt_press_callback:
            self.ptt_press_callback()

        logger.info("PTT 按下，开始录音...")
        self._bytes_captured = 0
        self._bytes_sent = 0
        self._session_frames.clear()
        self._recording = True
        self.asr.start_stream()


    def _end_session(self):
        logger.info("PTT 释放，停止录音...")

        # [PERF_METRIC] PTT Release / Human Voice End
        logger.info(f"[PERF_METRIC] 1_2_PTT_RELEASED_HUMAN_VOICE_END: {time.time()}")

        self._recording = False

        logger.info("等待音频队列处理完毕...")
        wait_start_time = time.time()
        max_wait_seconds = 5.0


        while not self._audio_q.empty():
            if time.time() - wait_start_time > max_wait_seconds:
                logger.warning(f"等待队列超时({max_wait_seconds}s)，可能丢失了 {self._audio_q.qsize()} 个音频块。")
                break
            time.sleep(0.05)

        if self._audio_q.empty():
            logger.info("音频队列已成功清空。")
        else:
            logger.warning(f"队列中仍有 {self._audio_q.qsize()} 个残留数据块。")

        final_text = self.asr.end_stream()

        self._print_statistics()

        if final_text:
            # [PERF_METRIC] PTT ASR End (Received final sentence)
            logger.info(f"[PERF_METRIC] 3_PTT_ASR_END_RECV_FINAL: {time.time()}")

            self._on_result(final_text)
        else:
            logger.warning("未获得识别结果")

    def _print_statistics(self):

        duration = self._bytes_sent / (self.target_sample_rate * 2) if self._bytes_sent > 0 else 0
        logger.info(f"统计: 捕获={self._bytes_captured}B, 发送={self._bytes_sent}B, 时长≈{duration:.1f}秒")

        if self._session_frames:
            all_samples = np.frombuffer(b''.join(self._session_frames), dtype=np.int16)
            rms = np.sqrt(np.mean(all_samples.astype(np.float32)**2)) if all_samples.size > 0 else 0
            logger.info(f"质量: RMS={rms:.1f}, 峰值={np.abs(all_samples).max() if all_samples.size > 0 else 0}")
            if rms < 100:
                logger.warning("音频能量过低，请检查麦克风音量或距离。")

        if self._save_pcm and self._session_frames:
            self._save_wav_file()

    def _save_wav_file(self):

        try:
            import wave
            with wave.open(self._save_pcm, 'wb') as wf:
                wf.setnchannels(self.channels)
                wf.setsampwidth(2)  # 16-bit
                wf.setframerate(self.target_sample_rate)
                wf.writeframes(b''.join(self._session_frames))
            logger.info(f"会话音频已保存至: {self._save_pcm}")
        except Exception as e:  # pylint: disable=broad-except
            logger.error(f"保存 .wav 文件失败: {e}")

    def run(self):

        self._threads.append(threading.Thread(target=self._record_loop, daemon=True, name="RecordLoop"))
        self._threads.append(threading.Thread(target=self._sender_loop, daemon=True, name="SenderLoop"))
        if self.evdev_path:
            self._threads.append(threading.Thread(target=self._evdev_listener, daemon=True, name="EvdevListener"))

        logger.info("启动所有服务线程...")
        for t in self._threads:
            t.start()
        logger.info("PTT ASR Listener is running in background.")

    def stop(self):
        """Stops all background threads gracefully."""
        logger.info("Stopping PTT ASR Listener...")
        self._stop_event.set()
        for t in self._threads:
            t.join(timeout=1.0)
        logger.info("PTT ASR Listener stopped.")


def find_evdev_device_path(device_name: str) -> Optional[str]:
    """
    按设备名称查找evdev设备路径。

    Args:
        device_name (str): 要查找的设备名称.

    Returns:
        Optional[str]: evdev设备路径, 如果找不到则为None.
    """
    logger.info(f"正在查找evdev设备，名称: '{device_name}'...")
    try:
        devices = [InputDevice(path) for path in list_devices()]
        for device in devices:
            if device.name == device_name:
                logger.info(f"找到匹配的evdev设备: {device.path} ({device.name})")
                return device.path
        logger.warning(f"未找到名为 '{device_name}' 的evdev设备。")
        return None
    except Exception as e:  # pylint: disable=broad-except
        logger.error(f"查找evdev设备时出错: {e}")
        return None


def find_audio_device_id(keyword_sets: List[List[str]]) -> Optional[int]:
    """
    按优先级顺序查找最佳的音频输入设备ID。

    Args:
        keyword_sets (List[List[str]]): 关键字集合的列表，例如:
            [['pipewire'], ['pulse'], ['KST'], ['bluez', 'headset']]

    Returns:
        Optional[int]: 找到的设备ID，如果都找不到则为None。
    """
    devices = sd.query_devices()
    for keywords in keyword_sets:
        logger.info(f"正在查找包含关键字 {keywords} 的音频输入设备...")
        for i, dev in enumerate(devices):
            if dev.get('max_input_channels', 0) > 0:
                dev_name_lower = dev['name'].lower()
                if all(keyword.lower() in dev_name_lower for keyword in keywords):
                    logger.info(f"到匹配设备: ID={i}, 名称='{dev['name']}'")
                    return i
    return None



def main():

    parser = argparse.ArgumentParser(
        description="用蓝牙对讲机PTT按键进行语音接收",
        formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument('--evdev', type=str, default=None,
                        help=f'evdev设备路径。\n默认: 自动查找名为 "{DEFAULT_EVDEV_DEVICE_NAME}" 的设备')
    parser.add_argument('--evdev-codes', type=str, default=DEFAULT_EVDEV_CODES,
                        help=f'evdev键码，逗号分隔：按下,释放。\n默认: {DEFAULT_EVDEV_CODES}')
    parser.add_argument('--save-pcm', type=str, default=None,
                        help='将录制的16kHz单声道音频保存到指定 .wav 文件路径')
    parser.add_argument('--gain', type=float, default=1.0, help='音频增益，用于放大或减小音量，默认1.0')
    parser.add_argument('--device', type=int, default=None,
                        help='手动指定音频设备ID。\n默认: 自动查找最佳设备。')
    parser.add_argument('--list-devices', action='store_true', help='列出所有可用音频设备并退出')
    args = parser.parse_args()

    if args.list_devices:
        print("\n" + "="*60 + "\n可用的音频设备:\n" + "="*60)
        for i, dev in enumerate(sd.query_devices()):
            in_ch = dev.get('max_input_channels', 0)
            out_ch = dev.get('max_output_channels', 0)
            print(f"[{i:2d}] {dev['name']}\n    输入:{in_ch}通道, 输出:{out_ch}通道, 默认采样率:{dev['default_samplerate']:.0f}Hz")
        print("\n提示: 程序会自动按优先级 PipeWire > PulseAudio > 物理设备 进行选择。\n" + "="*60)
        return

    evdev_path = args.evdev
    if evdev_path is None:
        evdev_path = find_evdev_device_path(DEFAULT_EVDEV_DEVICE_NAME)
        if evdev_path is None:
            logger.error(f"自动查找evdev设备 '{DEFAULT_EVDEV_DEVICE_NAME}' 失败！请使用 --evdev 手动指定路径。")
            return

    device_id = args.device
    if device_id is None:
        keyword_priority_list = VIRTUAL_DEVICE_KEYWORDS + PHYSICAL_DEVICE_KEYWORDS
        device_id = find_audio_device_id(keyword_priority_list)
        if device_id is None:
            logger.error("自动查找设备失败！未找到任何匹配的音频输入设备。")
            return

    def on_asr_result(text):
        logger.info(f"*** ASR Result via Callback: {text} ***")

    def on_ptt_press():
        logger.info("*** PTT Pressed via Callback ***")

    app = PTTWeChatASR(
        evdev_path=evdev_path,
        evdev_codes=args.evdev_codes,
        device_id=device_id,
        result_callback=on_asr_result,
        ptt_press_callback=on_ptt_press,
        save_pcm=args.save_pcm,
        gain=args.gain,
    )
    app.run()

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        logger.info("收到Ctrl+C中断信号，开始关闭程序...")
    finally:
        app.stop()
        logger.info("程序已安全退出。")


if __name__ == '__main__':
    main()
