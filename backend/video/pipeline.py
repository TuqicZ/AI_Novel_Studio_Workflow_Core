from __future__ import annotations
import json, logging, shutil
from pathlib import Path
from .director import DirectorAgent
from .tts import TTS
from .sdxl import SDXLGenerator
from .composer import Composer
from .svd import SVDGenerator

DEFAULT_NEGATIVE = 'lowres, bad anatomy, bad hands, text, error, missing fingers, watermark, blurry, extra limbs'


class VideoPipeline:
    """视频生产流水线：分集剧本 → 导演分镜 → 画面(SDXL/diffusers) + 图生视频(SVD) + 配音(TTS) → FFmpeg 合成成片。"""

    def __init__(self, root=None, settings=None):
        self.root = Path(root or Path(__file__).resolve().parents[2])
        self.settings = dict(settings or json.loads((self.root / 'config/settings.json').read_text(encoding='utf-8')))
        self.settings['_root'] = self.root
        self.log = logging.getLogger('video')
        self.director = DirectorAgent(self.settings, self.log)
        self.tts = TTS(self.settings, self.log)
        self.sdxl = SDXLGenerator(self.settings, self.log)
        self.composer = Composer(self.settings, self.log)
        self.svd = SVDGenerator(self.settings, self.log)
        self.vcfg = self.settings.get('video', {})
        self._speaker_voices = {}

    def _voice_for(self, speaker):
        """Assign voices in first-seen order within this instance, not across episodes."""
        speaker = (speaker or '').strip()
        if not speaker:
            return {}
        if speaker not in self._speaker_voices:
            pool = self.settings.get('tts', {}).get('voice_pool', [])
            idx = len(self._speaker_voices) % len(pool) if pool else 0
            self._speaker_voices[speaker] = pool[idx] if pool else {}
        return self._speaker_voices[speaker]

    def _speed_for(self, emotion):
        m = self.settings.get('tts', {}).get('emotion_speed', {})
        try:
            return float(m.get((emotion or '平静').strip(), 1.0))
        except (TypeError, ValueError):
            return 1.0

    def _wh(self):
        w, h = self.vcfg.get('resolution', '1280x720').lower().split('x')
        return int(w), int(h)

    def run(self, episode_path, progress=None):
        """Render an episode, replacing its frames, audio, work and clips directories.

        This method provides neither persistent checkpoints nor an execution lock.
        Callers must serialize runs targeting the same episode. Provider fallbacks
        can produce static or silent output rather than a full animated result.
        """
        episode_path = Path(episode_path)
        episode = json.loads(episode_path.read_text(encoding='utf-8'))
        book_id = episode.get('book_id', 0)
        ep_no = episode.get('episode', 1)
        outdir = self.root / self.vcfg.get('output_dir', 'output') / f'book_{book_id}' / f'EP{ep_no:03d}'
        for sub in ('frames', 'audio', 'work', 'clips'):
            d = outdir / sub
            if d.exists():
                shutil.rmtree(d)
            d.mkdir(parents=True, exist_ok=True)

        def report(p, msg):
            if progress:
                progress(max(0, min(100, int(p))), msg)

        # 1. 导演 Agent
        report(2, '导演 Agent 正在生成分镜脚本…')
        script = self.director.direct_episode(episode)
        shots = [s for sc in script.get('scenes', []) for s in sc.get('shots', [])]
        (outdir / 'script.json').write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding='utf-8')
        report(6, f'分镜完成，共 {len(shots)} 个镜头')

        # 2. 逐镜头生成画面 + 图生视频 + 配音
        use_sdxl = self.sdxl.available()
        use_svd = self.svd.available()
        report(8, ('SDXL 已就绪，生成画面中…' if use_sdxl else 'SDXL 未就绪，画面使用占位图')
               + ('；SVD 已就绪，画面将动态化' if use_svd else ''))
        w, h = self._wh()
        frames_map, audio_map, clips_map = {}, {}, {}
        total = max(1, len(shots))
        for i, shot in enumerate(shots, 1):
            base = 10 + 65 * (i - 1) // total
            # 画面
            if use_sdxl and (shot.get('prompt') or '').strip():
                report(base, f'SDXL 生成第 {i}/{len(shots)} 个镜头画面…')
                try:
                    frames_map[i] = self.sdxl.generate(
                        shot['prompt'], outdir / 'frames' / f'shot_{i:03d}.png',
                        negative=DEFAULT_NEGATIVE, width=w, height=h, seed=i)
                except Exception as e:
                    self.log.warning('SDXL 第 %s 镜头失败，使用占位图: %s', i, e)
            # SVD 图生视频（用定妆图动态化）
            if use_svd and frames_map.get(i):
                report(base + 30 // total, f'SVD 生成第 {i}/{len(shots)} 个镜头动态视频…')
                try:
                    clips_map[i] = self.svd.generate(frames_map[i],
                                                     outdir / 'clips' / f'shot_{i:03d}.mp4', seed=i)
                except Exception as e:
                    self.log.warning('SVD 第 %s 镜头失败，退回静态图: %s', i, e)
            # 配音
            dialogue = (shot.get('dialogue') or '').strip()
            if dialogue:
                report(base + 32 // total, f'TTS 合成第 {i}/{len(shots)} 个镜头配音…')
                voice = self._voice_for(shot.get('speaker'))
                speed = self._speed_for(shot.get('emotion'))
                audio = self.tts.synthesize(dialogue, outdir / 'audio' / f'shot_{i:03d}.mp3',
                                            voice=voice, speed=speed)
                if audio:
                    audio_map[i] = audio

        # 3. FFmpeg 合成
        report(80, 'FFmpeg 合成视频中…')
        video_path = outdir / f'EP{ep_no:03d}.mp4'
        self.composer.compose(shots, frames_map, audio_map, outdir / 'work', video_path,
                              progress=lambda p, m: report(80 + p // 8, m), clips_map=clips_map)
        report(100, '全部完成')
        return {
            'book_id': book_id,
            'episode': ep_no,
            'shots': len(shots),
            'script': str(outdir / 'script.json'),
            'video': str(video_path),
            'frames_generated': len(frames_map),
            'video_clips': len(clips_map),
            'audio_generated': len(audio_map),
            'sdxl_used': use_sdxl,
            'svd_used': use_svd,
        }
