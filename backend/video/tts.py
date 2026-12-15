from __future__ import annotations
import base64, logging
from pathlib import Path
try:
    import requests
except ImportError:
    requests = None


class TTS:
    """多 provider 语音合成。

    默认 provider=minimax（云端，需 API key），失败时尝试在线 edge-tts。
    两种提供方都会把台词发送到服务端，不提供完全离线的语音推理。
    台词为空时返回 None，由合成器生成静音或跳过配音。
    """

    def __init__(self, settings, logger=None):
        self.cfg = settings.get('tts', {})
        self.log = logger or logging.getLogger('tts')

    def synthesize(self, text: str, out_path: Path, voice: dict = None, speed: float = 1.0):
        """合成语音。

        voice: {'edge': 'zh-CN-...', 'minimax': 'male-qn-...'}，为 None 时用默认音色
        speed: 语速倍率（emotion 映射而来），1.0 为正常

        当前仅用 provider 选择是否先尝试 MiniMax，fallback 配置尚未参与分派。
        MiniMax 缺少凭据、被禁用或调用失败都会继续尝试 edge-tts。
        两者均不可用时返回 None，而不是把不存在的音频路径交给合成器。
        """
        text = (text or '').strip()
        out_path = Path(out_path)
        if not text:
            return None
        voice = voice or {}
        provider = self.cfg.get('provider', 'minimax')
        mm = self.cfg.get('minimax', {})
        if provider == 'minimax' and mm.get('enabled', True) and mm.get('api_key'):
            try:
                self._minimax(text, out_path, voice, speed)
                return out_path
            except Exception as e:
                self.log.warning('MiniMax TTS 失败，尝试回退 edge-tts: %s', e)
        try:
            return self._edge(text, out_path, voice, speed)
        except Exception as e:
            self.log.warning('edge-tts 也失败，该镜头跳过配音: %s', e)
            return None

    # ---------- MiniMax T2A V2（云端） ----------
    def _minimax(self, text: str, out_path: Path, voice: dict, speed: float):
        """向配置的服务端提交台词；鉴权信息放在请求头中，不应复制到诊断日志。"""
        if requests is None:
            raise RuntimeError('未安装 requests')
        mm = self.cfg['minimax']
        headers = {'Content-Type': 'application/json'}
        key = mm.get('api_key', '')
        gid = mm.get('group_id', '')
        # 兼容两种鉴权：老式 Bearer GroupId:ApiKey，新式 Bearer ApiKey + GroupId 头
        if gid:
            headers['Authorization'] = f'Bearer {gid}:{key}'
            headers['GroupId'] = gid
        else:
            headers['Authorization'] = f'Bearer {key}'
        payload = {
            'model': mm.get('model', 'speech-02-hd'),
            'text': text,
            'voice_setting': {
                'voice_id': voice.get('minimax') or mm.get('voice_id', 'male-qn-qingse'),
                'speed': round(float(speed) * float(mm.get('speed', 1.0)), 2),
                'vol': 1.0,
                'pitch': 0,
            },
            'audio_setting': {
                'sample_rate': int(mm.get('sample_rate', 32000)),
                'format': mm.get('format', 'mp3'),
                'channel': 1,
            },
        }
        r = requests.post(mm.get('base_url', 'https://api.minimax.chat/v1/t2a_v2'),
                          headers=headers, json=payload, timeout=120)
        r.raise_for_status()
        data = r.json()
        audio = (data.get('data') or {}).get('audio') or data.get('audio')
        if not audio:
            raise RuntimeError(f'MiniMax 未返回音频: {json_safe(data)}')
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(self._decode_audio(audio))
        return out_path

    @staticmethod
    def _decode_audio(audio) -> bytes:
        """兼容原始字节、十六进制和 Base64；纯十六进制字符串优先按新接口格式处理。"""
        if isinstance(audio, (bytes, bytearray)):
            return bytes(audio)
        s = str(audio)
        # MiniMax Speech-02 返回 hex 字符串；老接口返回 base64。先按 hex 处理。
        if len(s) % 2 == 0 and all(c in '0123456789abcdefABCDEF' for c in s):
            try:
                return bytes.fromhex(s)
            except ValueError:
                pass
        return base64.b64decode(s)

    # ---------- edge-tts（在线服务，需 pip install edge-tts） ----------
    def _edge(self, text: str, out_path: Path, voice: dict, speed: float):
        """调用在线语音服务；asyncio.run 要求当前线程没有正在运行的事件循环。"""
        try:
            import edge_tts
        except ImportError:
            raise RuntimeError('未安装 edge-tts，请执行 pip install edge-tts')
        import asyncio
        ec = self.cfg.get('edge', {})
        selected = voice.get('edge') or ec.get('voice', 'zh-CN-YunxiNeural')
        rate = f"{int(round((speed - 1.0) * 100)):+d}%"
        out_path.parent.mkdir(parents=True, exist_ok=True)

        async def _run():
            communicate = edge_tts.Communicate(text, selected, rate=rate)
            await communicate.save(str(out_path))

        asyncio.run(_run())
        return out_path


def json_safe(v):
    try:
        import json
        return json.dumps(v, ensure_ascii=False)[:500]
    except Exception:
        return str(v)[:500]
