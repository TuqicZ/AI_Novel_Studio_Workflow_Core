import sys
from pathlib import Path
from safetensors import safe_open

files = [
    r"D:\Devloper\ComfyUI_windows_portable_amd\ComfyUI_windows_portable\ComfyUI\models\checkpoints\ltx-video-2b-v0.9.5.safetensors",
    r"D:\Devloper\ComfyUI_windows_portable_amd\ComfyUI_windows_portable\ComfyUI\models\diffusion_models\wan2.2_ti2v_5B_fp16.safetensors",
    r"D:\Devloper\ComfyUI_windows_portable_amd\ComfyUI_windows_portable\ComfyUI\models\checkpoints\sd_xl_base_1.0.safetensors",
]
for p in files:
    path = Path(p)
    try:
        with safe_open(str(path), framework="pt") as f:
            keys = list(f.keys())
            print(f"{path.name}: 完整, 张量数={len(keys)}, 大小={path.stat().st_size/1e9:.2f}GB")
    except Exception as e:
        print(f"{path.name}: 损坏! {type(e).__name__}: {e}")
