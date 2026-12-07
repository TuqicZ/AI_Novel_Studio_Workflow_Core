from __future__ import annotations
import logging, subprocess
from pathlib import Path


class SVDGenerator:
    """SVD 图生视频生成器：调用 ComfyUI python_embeded 环境跑 SVD，再 ffmpeg 插帧到目标帧率。

    依赖：ComfyUI 便携版自带的 python_embeded（含 torch ROCm + diffusers）。
    """

    def __init__(self, settings, logger=None):
        self.cfg = settings.get('svd', {})
        self.python = self.cfg.get('python_path',
                                   r'D:\Devloper\ComfyUI_windows_portable_amd\ComfyUI_windows_portable\python_embeded\python.exe')
        self.worker = Path(__file__).resolve().parent / 'svd_worker.py'
        self.root = Path(settings.get('_root') or Path(__file__).resolve().parents[2])
        self.model = self.cfg.get('model_path', '')
        self.fps = int(self.cfg.get('fps', 30))
        self.log = logger or logging.getLogger('svd')

    def available(self) -> bool:
        return bool(self.cfg.get('enabled', True)) and Path(self.python).exists() and self.worker.exists()

    def generate(self, image_path, output_path, fps=None, seed=None) -> Path:
        """把一张图变成视频：SVD 生成 14 帧 → ffmpeg 插帧到目标 fps。"""
        image_path = Path(image_path).resolve()
        output_path = Path(output_path).resolve()
        output_path.parent.mkdir(parents=True, exist_ok=True)
        target_fps = int(fps or self.fps)
        seed = seed if seed is not None else 42
        raw = output_path.with_name(output_path.stem + '_raw.mp4')

        # 1. SVD 生成基础视频（14 帧 @ 7fps）
        cmd = [self.python, str(self.worker), '--image', str(image_path),
               '--output', str(raw), '--fps', '7', '--seed', str(seed)]
        if self.model:
            cmd += ['--model', str((self.root / self.model).resolve() if not Path(self.model).is_absolute() else self.model)]
        self.log.info('SVD 生成: %s', image_path.name)
        proc = subprocess.run(cmd, check=True, capture_output=True, text=True)
        if proc.stdout:
            self.log.debug('SVD stdout: %s', proc.stdout.strip())

        # 2. ffmpeg 插帧到目标帧率
        ffmpeg = self._find_ffmpeg()
        vf = f"minterpolate=fps={target_fps}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1"
        subprocess.run([ffmpeg, '-y', '-i', str(raw), '-vf', vf,
                        '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(output_path)],
                       check=True, capture_output=True, text=True)
        raw.unlink(missing_ok=True)
        return output_path

    @staticmethod
    def _find_ffmpeg() -> str:
        try:
            import imageio_ffmpeg
            return imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            return 'ffmpeg'
