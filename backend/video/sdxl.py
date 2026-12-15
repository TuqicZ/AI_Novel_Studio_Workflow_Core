from __future__ import annotations
import logging, subprocess
from pathlib import Path


class SDXLGenerator:
    """SDXL 文生图生成器：调用 ComfyUI python_embeded 环境跑 diffusers SDXL，绕开崩溃的 ComfyUI 服务。

    依赖：ComfyUI 便携版自带的 python_embeded（含 torch ROCm + diffusers）与 SDXL 单文件 checkpoint。
    """

    DEFAULT_PYTHON = r'D:\Devloper\ComfyUI_windows_portable_amd\ComfyUI_windows_portable\python_embeded\python.exe'
    DEFAULT_CKPT = r'D:\Devloper\ComfyUI_windows_portable_amd\ComfyUI_windows_portable\ComfyUI\models\checkpoints\sd_xl_base_1.0.safetensors'

    def __init__(self, settings, logger=None):
        self.cfg = settings.get('sdxl', {})
        self.python = self.cfg.get('python_path') or settings.get('svd', {}).get('python_path') or self.DEFAULT_PYTHON
        self.ckpt = self.cfg.get('checkpoint') or self.DEFAULT_CKPT
        self.worker = Path(__file__).resolve().parent / 'sd_worker.py'
        self.steps = int(self.cfg.get('steps', 30))
        self.cfg_scale = float(self.cfg.get('cfg_scale', 7.0))
        self.log = logger or logging.getLogger('sdxl')

    def available(self) -> bool:
        return bool(self.cfg.get('enabled', True)) and Path(self.python).exists() \
            and Path(self.ckpt).exists() and self.worker.exists()

    def generate(self, prompt, output_path, negative=None, width=1024, height=576,
                 seed=None, steps=None, cfg_scale=None) -> Path:
        """文生图：SDXL 全 GPU 推理，输出 PNG。"""
        output_path = Path(output_path).resolve()
        output_path.parent.mkdir(parents=True, exist_ok=True)
        seed = seed if seed is not None else 42
        cmd = [self.python, str(self.worker), '--prompt', prompt, '--output', str(output_path),
               '--checkpoint', str(self.ckpt),
               '--width', str(width), '--height', str(height),
               '--steps', str(steps or self.steps),
               '--cfg', str(cfg_scale or self.cfg_scale),
               '--seed', str(seed)]
        if negative:
            cmd += ['--negative', negative]
        self.log.info('SDXL 生成: %s', output_path.name)
        proc = subprocess.run(cmd, check=True, capture_output=True, text=True)
        if proc.stdout:
            self.log.debug('SDXL stdout: %s', proc.stdout.strip())
        return output_path
