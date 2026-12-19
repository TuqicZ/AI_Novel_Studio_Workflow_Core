from __future__ import annotations
import json, logging, shutil
from pathlib import Path
from .composer import Composer
from .contracts import DEGRADE, STRICT, StageFailed, StageOutcome
from .validation import validate_episode, validate_policy, validate_resolution, validate_shots
from .voice_cast import VoiceCast
from .director import DirectorAgent
from .sdxl import SDXLGenerator
from .svd import SVDGenerator
from .tts import TTS

DEFAULT_NEGATIVE = 'lowres, bad anatomy, bad hands, text, error, missing fingers, watermark, blurry, extra limbs'


class VideoPipeline:
    """视频生产流水线：分集剧本 → 导演分镜 → 画面(SDXL/diffusers) + 图生视频(SVD) + 配音(TTS) → FFmpeg 合成成片。

    生成器通过构造函数注入；默认仍创建真实提供方，但测试可传入假实现而不加载模型。
    ``policy`` 控制降级行为：``degrade`` 允许占位/静态/静音降级并记录原因，
    ``strict`` 在任何阶段降级时抛出 :class:`StageFailed`。
    """

    def __init__(self, root=None, settings=None, *, director=None, tts=None, sdxl=None,
                 svd=None, composer=None, policy=DEGRADE):
        self.root = Path(root or Path(__file__).resolve().parents[2])
        self.settings = dict(settings or json.loads((self.root / 'config/settings.json').read_text(encoding='utf-8')))
        self.settings['_root'] = self.root
        self.log = logging.getLogger('video')
        self.policy = validate_policy(policy)
        self.director = director if director is not None else DirectorAgent(self.settings, self.log)
        self.tts = tts if tts is not None else TTS(self.settings, self.log)
        self.sdxl = sdxl if sdxl is not None else SDXLGenerator(self.settings, self.log)
        self.composer = composer if composer is not None else Composer(self.settings, self.log)
        self.svd = svd if svd is not None else SVDGenerator(self.settings, self.log)
        self.vcfg = self.settings.get('video', {})
        self._voice_cast = None
        self._outcomes = []

    def providers(self) -> dict:
        """Report which implementation actually handled each stage."""
        return {
            'director': type(self.director).__name__,
            'image': type(self.sdxl).__name__,
            'video': type(self.svd).__name__,
            'speech': type(self.tts).__name__,
            'composer': type(self.composer).__name__,
        }

    def _record(self, stage, status, *, provider='', shot=None, reason='', artifact=None):
        outcome = StageOutcome(stage=stage, status=status, provider=provider, shot=shot,
                               reason=reason, artifact=str(artifact) if artifact else None)
        self._outcomes.append(outcome)
        if self.policy == STRICT and status in ('degraded', 'failed'):
            raise StageFailed(outcome)
        return outcome

    def _voice_for(self, speaker):
        """Resolve a persisted book-level voice; direct calls lazily use book 0."""
        speaker = (speaker or '').strip()
        if not speaker:
            return {}
        if self._voice_cast is None:
            self._voice_cast = VoiceCast(self.root, 0, self.settings)
        return self._voice_cast.voice_for(speaker)

    def _speed_for(self, emotion):
        m = self.settings.get('tts', {}).get('emotion_speed', {})
        try:
            return float(m.get((emotion or '平静').strip(), 1.0))
        except (TypeError, ValueError):
            return 1.0

    def _wh(self):
        return validate_resolution(self.vcfg.get('resolution', '1280x720'))

    def run(self, episode_path, progress=None):
        """Render an episode, replacing its frames, audio, work and clips directories.

        This method provides neither persistent checkpoints nor an execution lock.
        Callers must serialize runs targeting the same episode. Provider fallbacks
        can produce static or silent output rather than a full animated result.
        """
        self._outcomes = []
        episode_path = Path(episode_path)
        episode = validate_episode(json.loads(episode_path.read_text(encoding='utf-8')))
        width, height = validate_resolution(self.vcfg.get('resolution', '1280x720'))
        book_id = episode.get('book_id', 0)
        ep_no = episode.get('episode', 1)
        self._voice_cast = VoiceCast(self.root, book_id, self.settings)
        self._voice_cast.register_cast(
            episode.get('characters') or episode.get('characters_bible'),
            episode.get('character_aliases'),
        )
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
        self._voice_cast.register_cast(script.get('characters_bible'), script.get('character_aliases'))
        shots = [s for sc in script.get('scenes', []) for s in sc.get('shots', [])]
        validate_shots(shots)
        self._record('director', 'success', provider=str(script.get('directed_by') or type(self.director).__name__))
        (outdir / 'script.json').write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding='utf-8')
        report(6, f'分镜完成，共 {len(shots)} 个镜头')

        # 2. 逐镜头生成画面 + 图生视频 + 配音
        use_sdxl = self.sdxl.available()
        use_svd = self.svd.available()
        report(8, ('SDXL 已就绪，生成画面中…' if use_sdxl else 'SDXL 未就绪，画面使用占位图')
               + ('；SVD 已就绪，画面将动态化' if use_svd else ''))
        w, h = width, height
        frames_map, audio_map, clips_map = {}, {}, {}
        total = max(1, len(shots))
        for i, shot in enumerate(shots, 1):
            base = 10 + 65 * (i - 1) // total
            # 画面
            prompt = (shot.get('prompt') or '').strip()
            if use_sdxl and prompt:
                report(base, f'SDXL 生成第 {i}/{len(shots)} 个镜头画面…')
                try:
                    frames_map[i] = self.sdxl.generate(
                        shot['prompt'], outdir / 'frames' / f'shot_{i:03d}.png',
                        negative=DEFAULT_NEGATIVE, width=w, height=h, seed=i)
                    self._record('image', 'success', provider='sdxl', shot=i, artifact=frames_map[i])
                except Exception as e:
                    self.log.warning('SDXL 第 %s 镜头失败，使用占位图: %s', i, e)
                    self._record('image', 'degraded', provider='placeholder', shot=i,
                                 reason=f'SDXL failed: {e}')
            else:
                reason = 'SDXL unavailable' if not use_sdxl else 'empty prompt'
                self.log.warning('第 %s 镜头使用占位图（%s）', i, reason)
                self._record('image', 'degraded' if not use_sdxl else 'skipped',
                             provider='placeholder', shot=i, reason=reason)
            # SVD 图生视频（用定妆图动态化）
            if use_svd and frames_map.get(i):
                report(base + 30 // total, f'SVD 生成第 {i}/{len(shots)} 个镜头动态视频…')
                try:
                    clips_map[i] = self.svd.generate(frames_map[i],
                                                     outdir / 'clips' / f'shot_{i:03d}.mp4', seed=i)
                    self._record('video', 'success', provider='svd', shot=i, artifact=clips_map[i])
                except Exception as e:
                    self.log.warning('SVD 第 %s 镜头失败，退回静态图: %s', i, e)
                    self._record('video', 'degraded', provider='static-frame', shot=i,
                                 reason=f'SVD failed: {e}')
            else:
                reason = 'SVD unavailable' if not use_svd else 'no source frame'
                self._record('video', 'degraded' if not use_svd else 'skipped',
                             provider='static-frame', shot=i, reason=reason)
            # 配音
            dialogue = (shot.get('dialogue') or '').strip()
            if dialogue:
                report(base + 32 // total, f'TTS 合成第 {i}/{len(shots)} 个镜头配音…')
                voice = self._voice_for(shot.get('speaker'))
                speed = self._speed_for(shot.get('emotion'))
                try:
                    audio = self.tts.synthesize(dialogue, outdir / 'audio' / f'shot_{i:03d}.mp3',
                                                voice=voice, speed=speed)
                except Exception as e:
                    self.log.warning('TTS 第 %s 镜头失败，跳过配音: %s', i, e)
                    audio = None
                    self._record('speech', 'degraded', provider=type(self.tts).__name__, shot=i,
                                 reason=f'TTS failed: {e}')
                else:
                    if audio:
                        audio_map[i] = audio
                        self._record('speech', 'success', provider=type(self.tts).__name__, shot=i,
                                     artifact=audio)
                    else:
                        self.log.warning('第 %s 镜头未生成配音', i)
                        self._record('speech', 'degraded', provider=type(self.tts).__name__, shot=i,
                                     reason='provider returned no audio')
            else:
                self._record('speech', 'skipped', provider=type(self.tts).__name__, shot=i,
                             reason='blank dialogue')

        # 3. FFmpeg 合成
        report(80, 'FFmpeg 合成视频中…')
        video_path = outdir / f'EP{ep_no:03d}.mp4'
        try:
            self.composer.compose(shots, frames_map, audio_map, outdir / 'work', video_path,
                                  progress=lambda p, m: report(80 + p // 8, m), clips_map=clips_map)
        except Exception as e:
            self._outcomes.append(StageOutcome(stage='compose', status='failed',
                                               provider=type(self.composer).__name__, reason=str(e)))
            raise
        self._record('compose', 'success', provider=type(self.composer).__name__, artifact=video_path)
        for warning in self._voice_cast.warnings:
            self.log.warning('音色分配: %s', warning)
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
            'policy': self.policy,
            'providers': self.providers(),
            'stages': [outcome.as_dict() for outcome in self._outcomes],
            'degraded': any(outcome.status == 'degraded' for outcome in self._outcomes),
            'voice_warnings': list(self._voice_cast.warnings),
        }