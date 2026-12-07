#!/usr/bin/env python3
"""SDXL 文生图 worker（用 ComfyUI 的 python_embeded 环境运行，有 torch ROCm）。

用法:
  python_embeded\\python.exe sd_worker.py --prompt "..." --output out.png [--negative ...] [--width 1280] [--height 720] [--steps 30] [--cfg 7.0] [--seed 42]
"""
import argparse
import os
os.environ.setdefault('HF_ENDPOINT', 'https://hf-mirror.com')
import torch
from pathlib import Path

# SDXL 单文件 checkpoint，默认指向 ComfyUI 便携版，可用 --checkpoint 覆盖
SDXL_PATH = r'D:\Devloper\ComfyUI_windows_portable_amd\ComfyUI_windows_portable\ComfyUI\models\checkpoints\sd_xl_base_1.0.safetensors'


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--prompt', required=True)
    p.add_argument('--output', required=True)
    p.add_argument('--checkpoint', default=SDXL_PATH)
    p.add_argument('--negative', default='lowres, bad anatomy, bad hands, text, error, missing fingers, watermark, blurry, extra limbs')
    p.add_argument('--width', type=int, default=1024)
    p.add_argument('--height', type=int, default=576)
    p.add_argument('--steps', type=int, default=30)
    p.add_argument('--cfg', type=float, default=7.0)
    p.add_argument('--seed', type=int, default=42)
    a = p.parse_args()

    from diffusers import StableDiffusionXLPipeline

    pipe = StableDiffusionXLPipeline.from_single_file(a.checkpoint, torch_dtype=torch.float16)
    pipe.to('cuda')
    pipe.vae.to(torch.float32)

    generator = torch.manual_seed(a.seed)
    # 采样用 fp16 加速，latent 输出后手动升 float32 再走 VAE 解码，规避 fp16/fp32 混用错误
    result = pipe(
        prompt=a.prompt,
        negative_prompt=a.negative,
        width=a.width,
        height=a.height,
        num_inference_steps=a.steps,
        guidance_scale=a.cfg,
        generator=generator,
        output_type='latent',
    )
    latents = result.images.to(dtype=torch.float32)
    with torch.no_grad():
        image = pipe.vae.decode(latents / pipe.vae.config.scaling_factor, return_dict=False)[0]
    image = (image / 2 + 0.5).clamp(0, 1)
    image = image.cpu().permute(0, 2, 3, 1).float().numpy()[0]
    from PIL import Image
    Path(a.output).parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray((image * 255).astype('uint8')).save(a.output)
    print(f'SDXL完成: {a.output}')


if __name__ == '__main__':
    main()
