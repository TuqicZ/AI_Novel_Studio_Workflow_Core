#!/usr/bin/env python3
"""SVD 图生视频 worker（用 ComfyUI 的 python_embeded 环境运行，有 torch ROCm）。

用法:
  python_embeded\\python.exe svd_worker.py --image in.png --output out.mp4 [--frames 14] [--fps 7] [--seed 42]
"""
import argparse
import torch
from pathlib import Path

# 默认使用仓库内的 models/svd，可用 --model 覆盖
MODEL_PATH = str(Path(__file__).resolve().parents[2] / 'models' / 'svd')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--image', required=True)
    p.add_argument('--model', default=MODEL_PATH)
    p.add_argument('--output', required=True)
    p.add_argument('--frames', type=int, default=14)
    p.add_argument('--fps', type=int, default=7)
    p.add_argument('--seed', type=int, default=42)
    p.add_argument('--width', type=int, default=1024)
    p.add_argument('--height', type=int, default=576)
    a = p.parse_args()

    from diffusers import StableVideoDiffusionPipeline
    from diffusers.utils import load_image, export_to_video

    pipe = StableVideoDiffusionPipeline.from_pretrained(a.model, torch_dtype=torch.float16)
    pipe.to('cuda')

    image = load_image(a.image).resize((a.width, a.height))
    generator = torch.manual_seed(a.seed)
    frames = pipe(image, decode_chunk_size=4, generator=generator,
                  num_frames=a.frames).frames[0]
    Path(a.output).parent.mkdir(parents=True, exist_ok=True)
    export_to_video(frames, a.output, fps=a.fps)
    print(f'SVD完成: {a.output}')


if __name__ == '__main__':
    main()
