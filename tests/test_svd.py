#!/usr/bin/env python3
"""用 diffusers 直接推理 Stable Video Diffusion 图生视频（绕开 ComfyUI）。"""
import os, sys, time
from pathlib import Path

def main():
    os.environ.setdefault('HF_ENDPOINT', 'https://hf-mirror.com')  # 国内镜像
    import torch
    from diffusers import StableVideoDiffusionPipeline
    from diffusers.utils import load_image, export_to_video

    model_id = r'D:\Devloper\AI_Novel_Studio_Workflow_Core_Workflow_Ready\workflow_core\models\svd'
    print('加载模型:', model_id)
    pipe = StableVideoDiffusionPipeline.from_pretrained(model_id, torch_dtype=torch.float16)
    pipe.to('cuda')  # 全放 GPU，16GB 显存放得下 SVD fp16
    print('模型加载完成(全GPU)')

    img_candidates = [
        r'D:\Devloper\ComfyUI_windows_portable_amd\ComfyUI_windows_portable\ComfyUI\input\test_i2v_input.png',
        r'D:\Devloper\AI_Novel_Studio_Workflow_Core_Workflow_Ready\workflow_core\output\book_5\EP001\frames\novel_00002_.png',
    ]
    image = None
    for p in img_candidates:
        if Path(p).exists():
            image = load_image(p)
            print('使用输入图:', p)
            break
    if image is None:
        print('未找到输入图'); return
    image = image.resize((1024, 576))

    print('生成中…')
    generator = torch.manual_seed(42)
    t0 = time.time()
    frames = pipe(image, decode_chunk_size=4, generator=generator,
                  num_frames=14).frames[0]
    out = r'D:\Devloper\AI_Novel_Studio_Workflow_Core_Workflow_Ready\workflow_core\output\svd_test.mp4'
    export_to_video(frames, out, fps=7)
    print(f'完成, 耗时 {time.time()-t0:.1f}s, 输出: {out}')

if __name__ == '__main__':
    main()
