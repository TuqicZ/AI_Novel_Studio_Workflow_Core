from __future__ import annotations
import json, logging, os, shutil, uuid
from datetime import datetime, timezone
from pathlib import Path
from ..settings import load_settings, validate_settings
from ..workflow.episode_schema import normalize_episode
from .composer import Composer
from .contracts import DEGRADE, STRICT, StageFailed, StageOutcome
from .validation import validate_episode, validate_policy, validate_resolution, validate_shots
from .voice_cast import VoiceCast
from .director import DirectorAgent
from .episode_lock import EpisodeLock
from .run_manifest import RunManifest, fingerprint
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
                 svd=None, composer=None, policy=None):
        self.root = Path(root or Path(__file__).resolve().parents[2])
        self.settings = dict(validate_settings(
            settings if settings is not None else load_settings(self.root),
        ))
        self.settings['_root'] = self.root
        self.log = logging.getLogger('video')
        self.director = director if director is not None else DirectorAgent(self.settings, self.log)
        self.tts = tts if tts is not None else TTS(self.settings, self.log)
        self.sdxl = sdxl if sdxl is not None else SDXLGenerator(self.settings, self.log)
        self.composer = composer if composer is not None else Composer(self.settings, self.log)
        self.svd = svd if svd is not None else SVDGenerator(self.settings, self.log)
        self.vcfg = self.settings.get('video', {})
        self.policy = validate_policy(policy if policy is not None else self.vcfg.get('policy', DEGRADE))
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

    @staticmethod
    def _artifact_ok(path) -> bool:
        try:
            return bool(path) and Path(path).is_file() and Path(path).stat().st_size > 0
        except OSError:
            return False

    def run(self, episode_path, progress=None, *, regenerate=False, run_id=None, voice_overrides=None):
        """Render an episode without destroying earlier artifacts by default.

        Each run gets an isolated directory under ``runs/<run_id>``. Concurrent
        runs for the same episode are rejected instead of deleting each other's
        files, successful stages are reused when their input fingerprint is
        unchanged, and the final video is replaced atomically only after the
        composition succeeds. ``regenerate=True`` explicitly clears cached
        stages and intermediate directories.
        """
        self._outcomes = []
        episode_path = Path(episode_path)
        episode = validate_episode(normalize_episode(json.loads(episode_path.read_text(encoding='utf-8'))))
        width, height = validate_resolution(self.vcfg.get('resolution', '1280x720'))
        book_id = episode.get('book_id', 0)
        ep_no = episode.get('episode', 1)
        outdir = self.root / self.vcfg.get('output_dir', 'output') / f'book_{book_id}' / f'EP{ep_no:03d}'
        outdir.mkdir(parents=True, exist_ok=True)
        with EpisodeLock(outdir / '.episode.lock'):
            return self._run_locked(episode, outdir, book_id, ep_no, width, height,
                                    progress, regenerate, run_id, voice_overrides)

    def _run_locked(self, episode, outdir, book_id, ep_no, width, height,
                    progress, regenerate, run_id, voice_overrides=None):
        self._voice_cast = VoiceCast(self.root, book_id, self.settings)
        self._voice_cast.register_cast(
            episode.get('characters') or episode.get('characters_bible'),
            episode.get('character_aliases'),
        )

        def report(p, msg):
            if progress:
                progress(max(0, min(100, int(p))), msg)

        run_id = run_id or (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:8])
        run_dir = outdir / 'runs' / run_id
        workdir = run_dir / 'work'
        workdir.mkdir(parents=True, exist_ok=True)
        frames_dir, audio_dir, clips_dir = outdir / 'frames', outdir / 'audio', outdir / 'clips'
        for directory in (frames_dir, audio_dir, clips_dir):
            directory.mkdir(parents=True, exist_ok=True)
        manifest = RunManifest(outdir)
        if regenerate:
            manifest.reset()
            for directory in (frames_dir, audio_dir, clips_dir):
                if directory.exists():
                    shutil.rmtree(directory)
                directory.mkdir(parents=True, exist_ok=True)
        reused = 0

        # 1. 导演 Agent（可按指纹复用）
        script_path = outdir / 'script.json'
        script_fp = fingerprint({
            'stage': 'director', 'episode': episode, 'provider': type(self.director).__name__,
            'style_prompt': self.vcfg.get('style_prompt'),
            'shot_duration': self.vcfg.get('shot_duration_seconds'),
            'director': self.settings.get('director', {}),
        })
        cached_script = manifest.reusable_script(script_fp)
        if cached_script:
            script = json.loads(cached_script.read_text(encoding='utf-8'))
            reused += 1
            self._record('director', 'success', provider='cache', reason='reused')
            report(6, '复用已有分镜脚本…')
        else:
            report(2, '导演 Agent 正在生成分镜脚本…')
            script = self.director.direct_episode(episode)
            script_path.write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding='utf-8')
            manifest.record_script(script_fp, script_path,
                                   str(script.get('directed_by') or type(self.director).__name__))
            self._record('director', 'success', provider=str(script.get('directed_by') or type(self.director).__name__))
        self._voice_cast.register_cast(script.get('characters_bible'), script.get('character_aliases'))
        if voice_overrides:
            for speaker, providers in voice_overrides.items():
                for provider, voice_id in providers.items():
                    self._voice_cast.set_override(speaker, provider, voice_id)
        shots = [s for sc in script.get('scenes', []) for s in sc.get('shots', [])]
        validate_shots(shots)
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
            image_fp = fingerprint({
                'stage': 'image', 'prompt': prompt, 'negative': DEFAULT_NEGATIVE,
                'width': w, 'height': h, 'seed': i, 'sdxl': self.settings.get('sdxl', {}),
                'provider': type(self.sdxl).__name__,
            })
            cached_image = manifest.reusable_stage(i, 'image', image_fp)
            if cached_image:
                frames_map[i] = cached_image
                reused += 1
                self._record('image', 'success', provider='cache', shot=i, reason='reused', artifact=cached_image)
            elif use_sdxl and prompt:
                report(base, f'SDXL 生成第 {i}/{len(shots)} 个镜头画面…')
                try:
                    generated = self.sdxl.generate(
                        shot['prompt'], frames_dir / f'shot_{i:03d}.png',
                        negative=DEFAULT_NEGATIVE, width=w, height=h, seed=i)
                    if not self._artifact_ok(generated):
                        raise RuntimeError('image artifact missing or empty')
                    frames_map[i] = generated
                    manifest.record_stage(i, 'image', image_fp, generated, type(self.sdxl).__name__)
                    self._record('image', 'success', provider='sdxl', shot=i, artifact=generated)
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
            video_fp = fingerprint({
                'stage': 'video', 'image': image_fp, 'seed': i, 'svd': self.settings.get('svd', {}),
                'provider': type(self.svd).__name__,
            })
            cached_video = manifest.reusable_stage(i, 'video', video_fp)
            if cached_video:
                clips_map[i] = cached_video
                reused += 1
                self._record('video', 'success', provider='cache', shot=i, reason='reused', artifact=cached_video)
            elif use_svd and frames_map.get(i):
                report(base + 30 // total, f'SVD 生成第 {i}/{len(shots)} 个镜头动态视频…')
                try:
                    generated = self.svd.generate(frames_map[i],
                                                  clips_dir / f'shot_{i:03d}.mp4', seed=i)
                    if not self._artifact_ok(generated):
                        raise RuntimeError('video clip missing or empty')
                    clips_map[i] = generated
                    manifest.record_stage(i, 'video', video_fp, generated, type(self.svd).__name__)
                    self._record('video', 'success', provider='svd', shot=i, artifact=generated)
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
                voice = self._voice_for(shot.get('speaker'))
                speed = self._speed_for(shot.get('emotion'))
                audio_fp = fingerprint({
                    'stage': 'audio', 'dialogue': dialogue, 'voice': voice, 'speed': speed,
                    'emotion': shot.get('emotion'),
                    'tts': {key: value for key, value in self.settings.get('tts', {}).items()
                            if key != 'voice_pool'},
                    'provider': type(self.tts).__name__,
                })
                cached_audio = manifest.reusable_stage(i, 'audio', audio_fp)
                if cached_audio:
                    audio_map[i] = cached_audio
                    reused += 1
                    self._record('speech', 'success', provider='cache', shot=i, reason='reused', artifact=cached_audio)
                else:
                    report(base + 32 // total, f'TTS 合成第 {i}/{len(shots)} 个镜头配音…')
                    try:
                        audio = self.tts.synthesize(dialogue, audio_dir / f'shot_{i:03d}.mp3',
                                                    voice=voice, speed=speed)
                    except Exception as e:
                        self.log.warning('TTS 第 %s 镜头失败，跳过配音: %s', i, e)
                        audio = None
                        self._record('speech', 'degraded', provider=type(self.tts).__name__, shot=i,
                                     reason=f'TTS failed: {e}')
                    else:
                        if audio and self._artifact_ok(audio):
                            audio_map[i] = audio
                            speech_provider = getattr(self.tts, 'last_provider', None) or type(self.tts).__name__
                            manifest.record_stage(i, 'audio', audio_fp, audio, speech_provider)
                            self._record('speech', 'success', provider=speech_provider, shot=i,
                                         artifact=audio)
                        else:
                            self.log.warning('第 %s 镜头未生成配音', i)
                            self._record('speech', 'degraded', provider=type(self.tts).__name__, shot=i,
                                         reason='provider returned no audio')
            else:
                self._record('speech', 'skipped', provider=type(self.tts).__name__, shot=i,
                             reason='blank dialogue')

        # 3. FFmpeg 合成：先写运行目录，再原子替换最终成片
        report(80, 'FFmpeg 合成视频中…')
        video_path = outdir / f'EP{ep_no:03d}.mp4'
        pending_video = run_dir / video_path.name
        try:
            self.composer.compose(shots, frames_map, audio_map, workdir, pending_video,
                                  progress=lambda p, m: report(80 + p // 8, m), clips_map=clips_map)
        except Exception as e:
            self._outcomes.append(StageOutcome(stage='compose', status='failed',
                                               provider=type(self.composer).__name__, reason=str(e)))
            raise
        if not self._artifact_ok(pending_video):
            self._outcomes.append(StageOutcome(stage='compose', status='failed',
                                               provider=type(self.composer).__name__,
                                               reason='composed video missing or empty'))
            raise RuntimeError('composed video is missing or empty')
        os.replace(pending_video, video_path)
        self._record('compose', 'success', provider=type(self.composer).__name__, artifact=video_path)
        for warning in self._voice_cast.warnings:
            self.log.warning('音色分配: %s', warning)
        report(100, '全部完成')
        return {
            'book_id': book_id,
            'episode': ep_no,
            'shots': len(shots),
            'script': str(script_path),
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
            'run_id': run_id,
            'regenerate': bool(regenerate),
            'reused_stages': reused,
            'manifest': str(manifest.path),
        }