#!/usr/bin/env python3
"""测试 LTX-Video i2v 工作流能否在 AMD 上出视频。"""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.video.comfyui import ComfyUIClient

def main(model='ltx'):
    c = ComfyUIClient({'comfyui': {'base_url': 'http://127.0.0.1:8188', 'timeout_seconds': 900}})
    wf_file = 'config/ltx_i2v_workflow.json' if model == 'ltx' else 'config/wan22_ti2v_workflow.json'
    ui = json.loads(Path(wf_file).read_text(encoding='utf-8'))
    prompt = c.ui_to_api(ui, c.get_object_info())
    for node in prompt.values():
        if node['class_type'] == 'LoadImage':
            node['inputs']['image'] = 'test_i2v_input.png'
            print('LoadImage ->', node['inputs'].get('image'))
    print('节点数:', len(prompt), '提示词节点:')
    for nid, node in prompt.items():
        if node['class_type'] == 'CLIPTextEncode':
            print('  ', nid, node['_meta'].get('title'), ':', str(node['inputs'].get('text'))[:40])
    pid = c.submit(prompt)
    print('prompt_id:', pid)
    hist = c.wait(pid)
    for nid, out in hist.get('outputs', {}).items():
        for k in ('images', 'gifs', 'videos'):
            if k in out:
                print(f'输出 {nid} {k}:', [v.get('filename') for v in out[k]])

if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'ltx')
