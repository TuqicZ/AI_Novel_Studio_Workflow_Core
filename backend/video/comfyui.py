from __future__ import annotations
import copy, json, logging, random, time, uuid
from pathlib import Path
try:
    import requests
except ImportError:
    requests = None


class ComfyUIClient:
    """ComfyUI 客户端：提交 workflow → 轮询结果 → 下载图片。

    使用 ComfyUI 的 REST API：
      POST /prompt                提交 workflow（API 格式 prompt dict）
      GET  /history/{prompt_id}   查询执行结果
      GET  /view?filename=...     下载输出图片
    """

    def __init__(self, settings, logger=None):
        self.cfg = settings.get('comfyui', {})
        self.base = self.cfg.get('base_url', 'http://127.0.0.1:8188').rstrip('/')
        self.timeout = int(self.cfg.get('timeout_seconds', 600))
        self.log = logger or logging.getLogger('comfyui')

    def available(self) -> bool:
        if requests is None:
            return False
        try:
            return requests.get(f'{self.base}/system_stats', timeout=3).ok
        except Exception:
            return False

    def get_object_info(self, node_type: str = None):
        url = f'{self.base}/object_info' + (f'/{node_type}' if node_type else '')
        r = requests.get(url, timeout=15)
        r.raise_for_status()
        return r.json()

    @staticmethod
    def ui_to_api(workflow_ui: dict, object_info: dict) -> dict:
        """把 ComfyUI 前端保存的 UI 格式 workflow 转成 API 提交格式（prompt dict）。"""
        # widget 输入的类型（基本类型）；其余（MODEL/CLIP/VAE/LATENT/...）视为连线输入
        widget_types = {'STRING', 'INT', 'FLOAT', 'BOOLEAN', 'COMBO', 'SEED', 'SEED_CONTROL'}
        nodes = {n['id']: n for n in workflow_ui.get('nodes', [])}
        # 构建连接索引：目标节点 -> {目标输入槽位: [源节点id, 源输出槽位]}
        link_map = {}
        for link in workflow_ui.get('links', []):
            if not isinstance(link, (list, tuple)) or len(link) < 6:
                continue
            _, src, src_slot, dst, dst_slot, _ = link[:6]
            link_map.setdefault(dst, {})[dst_slot] = [str(src), src_slot]
        prompt = {}
        skip = {'Note', 'Reroute', 'PrimitiveNode', 'GroupNode', 'GroupNodeEntry', 'GroupNodeExit'}
        for nid, node in nodes.items():
            ctype = node.get('type', '')
            if ctype in skip:
                continue
            info = object_info.get(ctype)
            if not info:
                continue
            flat = []
            for section in ('required', 'optional'):
                for name, spec in (info.get('input', {}).get(section) or {}).items():
                    flat.append((name, spec))
            widget_values = list(node.get('widgets_values', []) or [])
            widget_idx = 0
            conn_slot = 0  # 连线输入独立编号
            inputs = {}
            for name, spec in flat:
                if not isinstance(spec, list) or not spec:
                    continue
                ptype = spec[0]
                is_combo = isinstance(ptype, list)  # COMBO 输入，spec[0] 是选项列表
                if isinstance(ptype, (list, tuple)):
                    ptype = ptype[0] if ptype else ''
                if is_combo or ptype in widget_types:
                    if widget_idx < len(widget_values):
                        inputs[name] = widget_values[widget_idx]
                        widget_idx += 1
                        # noise_seed 等带 control_after_generate 的输入，
                        # widgets_values 里额外有一个 randomize/fixed 控制值，跳过它
                        if len(spec) > 1 and isinstance(spec[1], dict) and spec[1].get('control_after_generate'):
                            widget_idx += 1
                else:
                    conn = link_map.get(nid, {}).get(conn_slot)
                    if conn:
                        inputs[name] = conn
                    conn_slot += 1
            prompt[str(nid)] = {'class_type': ctype, 'inputs': inputs,
                                '_meta': {'title': node.get('title', '')}}
        return prompt

    def submit(self, workflow: dict) -> str:
        r = requests.post(f'{self.base}/prompt',
                          json={'prompt': workflow, 'client_id': uuid.uuid4().hex},
                          timeout=30)
        r.raise_for_status()
        data = r.json()
        if data.get('node_errors'):
            raise RuntimeError(f'ComfyUI workflow 错误: {data["node_errors"]}')
        return data['prompt_id']

    def wait(self, prompt_id: str):
        deadline = time.time() + self.timeout
        while time.time() < deadline:
            r = requests.get(f'{self.base}/history/{prompt_id}', timeout=10)
            r.raise_for_status()
            h = r.json().get(prompt_id)
            if h:
                status = h.get('status', {})
                if status.get('status_str') == 'error':
                    raise RuntimeError('ComfyUI 执行出错')
                if status.get('completed'):
                    return h
            time.sleep(1.5)
        raise TimeoutError(f'ComfyUI 生成超时（>{self.timeout}s）')

    @staticmethod
    def extract_images(history_entry: dict) -> list:
        images = []
        for out in (history_entry.get('outputs') or {}).values():
            for img in out.get('images', []):
                images.append({
                    'filename': img['filename'],
                    'subfolder': img.get('subfolder', ''),
                    'type': img.get('type', 'output'),
                })
        return images

    def download_image(self, img: dict, dest_dir: Path):
        dest_dir = Path(dest_dir); dest_dir.mkdir(parents=True, exist_ok=True)
        r = requests.get(f'{self.base}/view',
                         params={'filename': img['filename'],
                                 'subfolder': img.get('subfolder', ''),
                                 'type': img.get('type', 'output')}, timeout=60)
        r.raise_for_status()
        dest = dest_dir / img['filename']
        dest.write_bytes(r.content)
        return dest

    # ---------- workflow 模板构建 ----------
    @staticmethod
    def build_workflow(template: dict, positive: str, negative: str = '',
                       width: int = 1280, height: int = 720, seed=None, steps=None, cfg=None) -> dict:
        """把模板里的占位符替换成实际参数。

        模板支持两种写法：
        1) CLIPTextEncode 节点的 text 写成 __POSITIVE__ / __NEGATIVE__ 占位符；
        2) 直接从 ComfyUI「Export (API)」导出的标准 workflow，按 _meta.title 自动识别正/负向提示词节点。
        """
        wf = copy.deepcopy(template)
        seed = seed if seed is not None else random.randint(0, 2 ** 31)
        for node in wf.values():
            cls = node.get('class_type', '')
            inputs = node.get('inputs', {})
            if cls == 'CLIPTextEncode':
                text = inputs.get('text', '')
                title = str(node.get('_meta', {}).get('title', ''))
                if '__POSITIVE__' in text:
                    inputs['text'] = text.replace('__POSITIVE__', positive)
                elif '__NEGATIVE__' in text:
                    inputs['text'] = text.replace('__NEGATIVE__', negative)
                elif 'negative' in title.lower():
                    inputs['text'] = negative
                else:
                    inputs['text'] = positive
            elif cls == 'EmptyLatentImage':
                inputs['width'] = width
                inputs['height'] = height
            elif cls == 'KSampler':
                inputs['seed'] = seed
                if steps is not None:
                    inputs['steps'] = steps
                if cfg is not None:
                    inputs['cfg'] = cfg
        return wf


# 内置默认文生图模板（SDXL，API 格式）。ckpt_name 需改成你 ComfyUI 里实际的模型文件名。
DEFAULT_T2I_WORKFLOW = {
    '4': {'class_type': 'CheckpointLoaderSimple',
          'inputs': {'ckpt_name': 'sd_xl_base_1.0.safetensors'}},
    '6': {'class_type': 'CLIPTextEncode', 'inputs': {'text': '__POSITIVE__', 'clip': ['4', 1]}},
    '7': {'class_type': 'CLIPTextEncode', 'inputs': {'text': '__NEGATIVE__', 'clip': ['4', 1]}},
    '5': {'class_type': 'EmptyLatentImage', 'inputs': {'width': 1280, 'height': 720, 'batch_size': 1}},
    '3': {'class_type': 'KSampler',
          'inputs': {'seed': 0, 'steps': 25, 'cfg': 7.0, 'sampler_name': 'euler',
                     'scheduler': 'normal', 'denoise': 1.0,
                     'model': ['4', 0], 'positive': ['6', 0], 'negative': ['7', 0],
                     'latent_image': ['5', 0]}},
    '8': {'class_type': 'VAEDecode', 'inputs': {'samples': ['3', 0], 'vae': ['4', 2]}},
    '9': {'class_type': 'SaveImage', 'inputs': {'filename_prefix': 'novel', 'images': ['8', 0]}},
}


def load_workflow_template(settings) -> dict:
    """优先从 settings 指定的模板文件加载，文件不存在则返回内置 SDXL 模板。"""
    root = settings.get('_root')
    path = settings.get('comfyui', {}).get('workflow_t2i')
    if path and root:
        p = Path(root) / path
        if p.exists():
            try:
                data = json.loads(p.read_text(encoding='utf-8'))
                # 兼容两种格式：直接的 prompt dict，或 ComfyUI 完整导出的 {"nodes":..., "links":...}（仅提示）
                if isinstance(data, dict) and any(isinstance(v, dict) and 'class_type' in v for v in data.values()):
                    return data
            except Exception:
                pass
    return copy.deepcopy(DEFAULT_T2I_WORKFLOW)
