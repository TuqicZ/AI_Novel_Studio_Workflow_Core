from __future__ import annotations
import logging, shutil, subprocess
from pathlib import Path


class Composer:
    """FFmpeg 合成器：把每个镜头的画面 + 配音合成片段，再拼接成 MP4，可选烧录字幕。"""

    def __init__(self, settings, logger=None):
        self.vcfg = settings.get('video', {})
        self.ffmpeg = settings.get('ffmpeg', {}).get('binary', 'ffmpeg')
        self.resolution = self.vcfg.get('resolution', '1280x720')
        self.fps = int(self.vcfg.get('fps', 24))
        self.subtitle_enabled = bool(self.vcfg.get('subtitle', True))
        self.log = logger or logging.getLogger('composer')
        self.has_ffmpeg = False
        self._ffmpeg_bin = None
        candidates = [self.ffmpeg]
        try:  # imageio-ffmpeg 自带静态二进制，避免依赖系统 PATH
            import imageio_ffmpeg
            candidates.append(imageio_ffmpeg.get_ffmpeg_exe())
        except Exception:
            pass
        for c in candidates:
            try:
                subprocess.run([c, '-version'], capture_output=True, check=True)
                self._ffmpeg_bin = c
                self.has_ffmpeg = True
                break
            except Exception:
                continue
        if not self.has_ffmpeg:
            self.log.error('未检测到 ffmpeg，请安装并加入 PATH（https://ffmpeg.org）或 pip install imageio-ffmpeg')

    def _wh(self):
        w, h = self.resolution.lower().split('x')
        return int(w), int(h)

    def compose(self, shots, frames_map, audio_map, workdir, out_path, progress=None, clips_map=None):
        """合成整集。

        shots:      分镜列表（每个含 shot/dialogue/duration）
        frames_map: {shot序号: 画面文件路径或 None}
        audio_map:  {shot序号: 音频文件路径或 None}
        clips_map:  {shot序号: 视频片段路径或 None}（图生视频产物，优先于静态图）
        """
        if not self.has_ffmpeg:
            raise RuntimeError('ffmpeg 不可用')
        workdir = Path(workdir); workdir.mkdir(parents=True, exist_ok=True)
        out_path = Path(out_path); out_path.parent.mkdir(parents=True, exist_ok=True)
        w, h = self._wh()

        segments = []
        subtitles = []
        cursor = 0.0
        total = len(shots)
        for i, shot in enumerate(shots, 1):
            duration = float(shot.get('duration', 4) or 4)
            seg = workdir / f'seg_{i:03d}.mp4'
            clip = clips_map.get(i) if clips_map else None
            self._render_segment(frames_map.get(i), clip, audio_map.get(i), duration, seg, w, h)
            segments.append(seg)
            dialogue = (shot.get('dialogue') or '').strip()
            if dialogue:
                subtitles.append((cursor, cursor + duration, dialogue))
            cursor += duration
            if progress:
                progress(round(10 + 70 * i / total), f'合成镜头 {i}/{total}…')

        concat = self._concat(segments, workdir / 'concat.mp4')

        if subtitles:
            srt = self._write_srt(subtitles, workdir / 'subs.srt')
            try:
                return self._burn_subtitles(concat, srt, out_path)
            except Exception as e:
                self.log.warning('字幕烧录失败，输出无字幕视频并保留 srt: %s', e)
                shutil.copy(concat, out_path)
                return out_path
        shutil.copy(concat, out_path)
        return out_path

    def _render_segment(self, frame, clip, audio, duration, seg, w, h):
        cmd = [self._ffmpeg_bin, '-y']
        if clip and Path(clip).exists():
            # 视频片段：循环播放以填满镜头时长
            cmd += ['-stream_loop', '-1', '-i', str(clip)]
        elif frame and Path(frame).exists():
            cmd += ['-loop', '1', '-i', str(frame)]
        else:
            cmd += ['-f', 'lavfi', '-i', f'color=c=#14162b:s={w}x{h}:r={self.fps}']
        has_audio = bool(audio and Path(audio).exists())
        if has_audio:
            cmd += ['-i', str(audio)]
        cmd += ['-t', f'{duration:.2f}']
        vf = (f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
              f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2")
        cmd += ['-vf', vf, '-r', str(self.fps), '-c:v', 'libx264', '-pix_fmt', 'yuv420p']
        cmd += ['-c:a', 'aac'] if has_audio else ['-an']
        cmd += [str(seg)]
        subprocess.run(cmd, capture_output=True, check=True)

    def _concat(self, segments, out):
        listfile = out.with_suffix('.txt')
        listfile.write_text('\n'.join(f"file '{s.as_posix()}'" for s in segments), encoding='utf-8')
        subprocess.run([self._ffmpeg_bin, '-y', '-f', 'concat', '-safe', '0', '-i', str(listfile),
                        '-c', 'copy', str(out)], capture_output=True, check=True)
        return out

    @staticmethod
    def _write_srt(subs, path):
        lines = []
        for i, (start, end, text) in enumerate(subs, 1):
            lines += [str(i), f'{Composer._ts(start)} --> {Composer._ts(end)}', text, '']
        path.write_text('\n'.join(lines), encoding='utf-8')
        return path

    @staticmethod
    def _ts(sec):
        h = int(sec // 3600); m = int((sec % 3600) // 60); s = sec % 60
        return f'{h:02d}:{m:02d}:{s:06.3f}'.replace('.', ',')

    def _burn_subtitles(self, video, srt, out):
        # Windows 上 ffmpeg subtitles filter 需把路径里的冒号转义
        srt_path = str(srt).replace('\\', '/').replace(':', '\\:')
        vf = f"subtitles='{srt_path}'"
        subprocess.run([self._ffmpeg_bin, '-y', '-i', str(video), '-vf', vf,
                        '-c:a', 'copy', str(out)], capture_output=True, check=True)
        return out
