import argparse
import base64
import io
import json
import os
import time
import wave
from pathlib import Path
from typing import Iterator, Optional
import yaml
from tencentcloud.common import credential
from tencentcloud.common.profile.client_profile import ClientProfile
from tencentcloud.common.profile.http_profile import HttpProfile
from tencentcloud.trtc.v20190722 import trtc_client, models
from embodied_perception.common.utils.colored_logger import ColoredLogger


"""
使用腾讯云TRTC TTS服务(AI Talk)合成语音
"""


def pcm_to_wav(pcm_data: bytes, sample_rate: int, channels: int, bits_per_sample: int) -> bytes:
    if not pcm_data:
        return b""
    output = io.BytesIO()
    with wave.open(output, "wb") as wav_file:
        wav_file.setnchannels(channels)
        wav_file.setsampwidth(bits_per_sample // 8)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(pcm_data)
    data = output.getvalue()
    output.close()
    return data


def _create_trtc_client(region: str):
    secret_id = os.getenv("TENCENTCLOUD_SECRET_ID")
    secret_key = os.getenv("TENCENTCLOUD_SECRET_KEY")
    if not secret_id or not secret_key:
        raise EnvironmentError("环境变量未设置 TENCENTCLOUD_SECRET_ID/TENCENTCLOUD_SECRET_KEY")
    cred = credential.Credential(secret_id, secret_key)

    http_profile = HttpProfile()
    http_profile.endpoint = "trtc.ai.tencentcloudapi.com"
    http_profile.reqTimeout = 120
    http_profile.keepAlive = True

    client_profile = ClientProfile()
    client_profile.httpProfile = http_profile

    return trtc_client.TrtcClient(cred, region, client_profile)


def _parse_sse_event(event):
    audio_b64 = None
    is_end = False
    try:
        if isinstance(event, dict) and "data" in event:
            payload = event["data"]
            if isinstance(payload, str):
                obj = json.loads(payload)
                if obj.get("Type") in ("chunk", "audio"):
                    audio_b64 = obj.get("Audio")
                    is_end = bool(obj.get("IsEnd", False))
    except Exception:  # pylint: disable=broad-except
        pass
    return audio_b64, is_end


class TRTCTTSClient:


    def __init__(self):
        self.logger = ColoredLogger.get_logger(__name__)
        cfg_path = Path(__file__).resolve().parents[1] / "config" / "audio_config.yaml"
        with open(cfg_path, "r", encoding="utf-8") as f:
            all_cfg = yaml.safe_load(f) or {}

        tencent_cfg = (all_cfg.get("trtc") or {}).get("tts") or {}

        self.region = tencent_cfg.get("region", "ap-beijing")

        # self.sdk_app_id = int(tencent_cfg.get("sdk_app_id"))
        # self.api_key = tencent_cfg.get("api_key")

        self.sdk_app_id = int(os.getenv("TRTC_SDK_APP_ID"))
        if not self.sdk_app_id:
            raise EnvironmentError("环境变量未设置 TRTC_SDK_APP_ID")

        self.api_key = os.getenv("TRTC_API_KEY")
        if not self.api_key:
            raise EnvironmentError("环境变量未设置 TRTC_API_KEY")

        self.voice_id = tencent_cfg.get("voice_id")
        self.audio_format = tencent_cfg.get("audio_format", "pcm")
        self.sample_rate = int(tencent_cfg.get("sample_rate"))
        self.channels = int(tencent_cfg.get("channels"))
        self.bits_per_sample = int(tencent_cfg.get("bits_per_sample"))
        self.output_dir = tencent_cfg.get("output_dir", "")
        self.default_ext = "wav"

        self._client = _create_trtc_client(self.region)

        if not self.sdk_app_id:
            raise ValueError("tencent cloud trtc.tts.sdk_app_id 未配置")

    def _tts_sse(self, text: str) -> Iterator[bytes]:
        req = models.TextToSpeechSSERequest()
        params = {
            "Text": text,
            "Voice": {"VoiceId": self.voice_id},
            "SdkAppId": self.sdk_app_id,
        }
        if self.api_key:
            params["APIKey"] = self.api_key
        if self.audio_format:
            params["AudioFormat"] = {"Format": self.audio_format}

        req.from_json_string(json.dumps(params))
        resp = self._client.TextToSpeechSSE(req)

        # 优先走流式
        if hasattr(resp, "__iter__") and hasattr(resp, "__next__"):
            for event in resp:
                audio_b64, is_end = _parse_sse_event(event)
                if audio_b64:
                    try:
                        yield base64.b64decode(audio_b64)
                    except Exception:  # pylint: disable=broad-except
                        continue
                if is_end:
                    break
            return

        # 兜底方案：非流式
        if hasattr(resp, "Audio") and resp.Audio:
            yield base64.b64decode(resp.Audio)
            return

        raise RuntimeError("SSE流式TTS: 响应中未找到音频数据")

    def synthesize_to_stream(self, text: str) -> Iterator[bytes]:
        """
        返回PCM chunk流（用于流式实时播放）
        """
        if not text:
            return
        for chunk in self._tts_sse(text):
            if chunk:
                yield chunk

    def synthesize_to_file(self, text: str, output_file: Optional[str] = None) -> bool:
        """
        将合成后的PCM合并然后封装为WAV保存到output_file
        """
        if not text:
            self.logger.error("Error: Input text is empty")
            return False

        if not output_file:
            ts = time.strftime("%Y%m%d_%H%M%S")
            base_dir = (self.output_dir or "").strip()
            if not base_dir:
                base_dir = os.getcwd()
            else:
                os.makedirs(base_dir, exist_ok=True)
            output_file = os.path.join(base_dir, f"tts_{ts}.{self.default_ext}")
        else:
            os.makedirs(os.path.dirname(output_file) or ".", exist_ok=True)

        try:
            pcm_total = bytearray()
            for chunk in self._tts_sse(text):
                if chunk:
                    pcm_total.extend(chunk)

            if not pcm_total:
                self.logger.error("Error: 未收到音频数据")
                return False

            wav_bytes = pcm_to_wav(
                bytes(pcm_total),
                sample_rate=self.sample_rate,
                channels=self.channels,
                bits_per_sample=self.bits_per_sample,
            )

            with open(output_file, "wb") as f:
                f.write(wav_bytes)

            self.logger.info(f"TRTC TTS synthesis completed, output dir: {output_file}")
            return True

        except Exception as e:  # pylint: disable=broad-except
            self.logger.error(f"Error {e}")
            return False


def main():

    parser = argparse.ArgumentParser(description="Tencent Cloud TRTC Text-to-Speech")
    input_group = parser.add_mutually_exclusive_group(required=True)
    input_group.add_argument("--text", help="Text string to synthesize")
    input_group.add_argument("--input-file", help="Path to a text file")
    parser.add_argument("--output", help="Output audio file path")
    args = parser.parse_args()

    client = TRTCTTSClient()
    if args.text:
        text = args.text
    else:
        with open(args.input_file, "r", encoding="utf-8") as f:
            text = f.read()

    ok = client.synthesize_to_file(text, args.output)
    return 0 if ok else 1


if __name__ == "__main__":
    main()
