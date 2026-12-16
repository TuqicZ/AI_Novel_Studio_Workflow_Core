from __future__ import annotations
import json, logging
try: import requests
except ImportError: requests=None
class QwenAgent:
    def __init__(self, settings, logger=None): self.cfg=settings.get('ollama',{}); self.log=logger or logging.getLogger(__name__)
    def available(self):
        """Probe server reachability, not whether the requested model is installed."""
        if not self.cfg.get('enabled',True) or requests is None:return False
        try:return requests.get(self.cfg.get('base_url','http://127.0.0.1:11434')+'/api/tags',timeout=2).ok
        except Exception:return False
    def complete_json(self, prompt, schema_hint):
        """Return decoded JSON, or None when the service, request or decoding fails.

        Callers must validate the JSON shape before replacing rule-based results.
        """
        if not self.available(): return None
        payload={'model':self.cfg.get('model','qwen2.5:14b'),'prompt':prompt+'\n只输出JSON，不要Markdown。结构：'+schema_hint,'stream':False,'format':'json'}
        try:
            r=requests.post(self.cfg.get('base_url')+'/api/generate',json=payload,timeout=self.cfg.get('timeout_seconds',120)); r.raise_for_status(); return json.loads(r.json().get('response','{}'))
        except Exception as e:self.log.warning('Ollama调用失败，回退规则引擎: %s',e); return None
