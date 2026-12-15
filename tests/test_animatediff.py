#!/usr/bin/env python3
"""测试 AnimateDiff SDXL 文生视频能否在 AMD 上出片。"""
import sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.video.comfyui import ComfyUIClient

def build_t2v():
    return {
        "1": {"class_type": "CheckpointLoaderSimple",
              "inputs": {"ckpt_name": "sd_xl_base_1.0.safetensors"}},
        "2": {"class_type": "ADE_AnimateDiffLoaderGen1",
              "inputs": {"model": ["1", 0], "model_name": "mm_sdxl_v10_beta.ckpt",
                         "beta_schedule": "sqrt_linear (AnimateDiff)"}},
        "3": {"class_type": "CLIPTextEncode",
              "inputs": {"text": "a fox running in a forest, cinematic, smooth motion",
                         "clip": ["1", 1]}},
        "4": {"class_type": "CLIPTextEncode",
              "inputs": {"text": "low quality, blurry, static, text, watermark",
                         "clip": ["1", 1]}},
        "5": {"class_type": "ADE_EmptyLatentImageLarge",
              "inputs": {"width": 1024, "height": 1024, "batch_size": 16}},
        "6": {"class_type": "KSampler",
              "inputs": {"model": ["2", 0], "positive": ["3", 0], "negative": ["4", 0],
                         "latent_image": ["5", 0], "seed": 12345, "steps": 20, "cfg": 8.0,
                         "sampler_name": "euler", "scheduler": "normal", "denoise": 1.0}},
        "7": {"class_type": "VAEDecode",
              "inputs": {"samples": ["6", 0], "vae": ["1", 2]}},
        "8": {"class_type": "CreateVideo",
              "inputs": {"images": ["7", 0], "fps": 8.0}},
        "9": {"class_type": "SaveVideo",
              "inputs": {"video": ["8", 0], "filename_prefix": "anim", "format": "h264"}},
    }

def main():
    c = ComfyUIClient({'comfyui': {'base_url': 'http://127.0.0.1:8188', 'timeout_seconds': 900}})
    pid = c.submit(build_t2v())
    print('prompt_id:', pid)
    hist = c.wait(pid)
    for nid, out in hist.get('outputs', {}).items():
        for k in ('images', 'gifs', 'videos'):
            if k in out:
                print(f'输出 {nid} {k}:', [v.get('filename') for v in out[k]])

if __name__ == '__main__':
    main()
