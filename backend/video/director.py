from __future__ import annotations
import json, logging
from pathlib import Path
from ..agents.qwen import QwenAgent


class DirectorAgent:
    """导演 Agent：把「分集剧本」(episodes/*.json) 补全成可拍摄的「分镜脚本」。

    对每个 scene 调用本地 Ollama(qwen2.5)，输出结构化的镜头列表：
    每个镜头包含景别、运镜、英文画面提示词(prompt，供 ComfyUI 使用)、说话人、情绪、台词、时长。
    Ollama 不可用或失败时，回退为规则生成的单镜头分镜。
    """

    # 常见于「XX说道」误提取的状语/动词，作为说话人时应被清空
    SPEAKER_STOP = ('说道', '叫道', '喊道', '问道', '回答', '低声', '大声', '淡淡',
                    '对我', '肩膀', '摇头', '冷笑', '看着', '开口', '喃喃')

    def __init__(self, settings, logger=None):
        self.cfg = settings.get('director', {})
        self.shot_duration = int(settings.get('video', {}).get('shot_duration_seconds', 4))
        self.style_prompt = settings.get('video', {}).get('style_prompt', 'cinematic film still, photorealistic')
        self.root = Path(settings.get('_root') or Path(__file__).resolve().parents[2])
        self.qwen = QwenAgent(settings, logger)
        self.log = logger or logging.getLogger('director')

    def available(self) -> bool:
        return bool(self.cfg.get('enabled', True)) and self.qwen.available()

    def direct_episode(self, episode: dict) -> dict:
        """处理一整集：先生成角色设定表，再逐场景分镜（保证角色/画风一致）。"""
        ep = json.loads(json.dumps(episode, ensure_ascii=False))  # 深拷贝，避免污染原文件
        scenes = ep.get('scenes', [])
        # 阶段 1：角色设定表（外貌/衣着/音色固定，跨镜头一致）
        bible = self._character_bible(ep)
        directed_scenes = []
        for i, sc in enumerate(scenes):
            self.log.info('导演处理场景 %s/%s', i + 1, len(scenes))
            directed_scenes.append(self.direct_scene(sc, bible))
        ep['scenes'] = directed_scenes
        ep['characters_bible'] = bible
        ep['style_prompt'] = self.style_prompt
        ep['directed'] = True
        ep['directed_by'] = 'ollama' if self.available() else 'rule-fallback'
        return ep

    def _character_bible(self, ep: dict) -> list:
        """获取角色固定设定（外貌/衣着/音色）。

        优先读取用户已确认/编辑过的资产文件 config/characters_book_{book_id}.json；
        不存在则自动生成并保存，用户可手动改衣着后重跑复用（保证跨集一致）。
        """
        book_id = ep.get('book_id', 0)
        asset_file = self.root / 'config' / f'characters_book_{book_id}.json'
        if asset_file.exists():
            try:
                chars = json.loads(asset_file.read_text(encoding='utf-8')).get('characters', [])
                if chars:
                    return [c for c in chars if isinstance(c, dict) and self._clean_speaker(c.get('name'))]
            except Exception as e:
                self.log.warning('读取角色资产文件失败: %s', e)
        chars = self._generate_bible(ep)
        if chars:
            try:
                asset_file.write_text(json.dumps(
                    {'book_id': book_id, 'characters': chars}, ensure_ascii=False, indent=2), encoding='utf-8')
            except Exception as e:
                self.log.warning('保存角色资产文件失败: %s', e)
        return chars

    def _generate_bible(self, ep: dict) -> list:
        """从整集剧情提取角色固定设定（外貌/衣着/音色），用于所有镜头保持人物一致。"""
        if not self.available():
            return []
        all_text = ' '.join((sc.get('action') or '') for sc in ep.get('scenes', []))[:2500]
        if not all_text.strip():
            return []
        schema = ('{"characters":[{"name":"角色名","gender":"男/女",'
                  '"appearance":"英文外貌描述(发型/脸型/五官/年龄/体型，固定不变)",'
                  '"outfit":"衣着描述(中文)",'
                  '"voice":"音色描述(如 低沉男声/清脆女声)"}]}')
        prompt = (
            '你是影视角色设定师。请从下面的剧情中提取 2-6 个主要角色，'
            '为每个角色设计一套固定不变的人物形象设定，后续所有镜头都要严格遵守以保持角色一致。\n'
            f'剧情：{all_text}\n'
            '要求：appearance 用英文写，包含发型、脸型、五官、年龄感、身高体型；'
            'outfit 用中文写该角色本集主要穿着；voice 用简短中文描述音色。'
        )
        ai = self.qwen.complete_json(prompt, schema)
        if isinstance(ai, dict) and isinstance(ai.get('characters'), list) and ai['characters']:
            return [c for c in ai['characters']
                    if isinstance(c, dict) and self._clean_speaker(c.get('name'))]
        return []

    def direct_scene(self, scene: dict, bible: list) -> dict:
        action = (scene.get('action') or '').strip() or (scene.get('title') or '').strip()
        if self.available() and action:
            shots = self._llm_shots(action, bible)
            if shots:
                return {
                    'scene': scene.get('scene'),
                    'chapter_no': scene.get('chapter_no'),
                    'location': shots.get('location') or scene.get('location') or '未定场景',
                    'shots': self._normalize_shots(shots.get('shots', [])),
                }
        return self._fallback_scene(scene, action)

    def _llm_shots(self, action: str, bible: list):
        schema = ('{"location":"场景地点","shots":[{"shot":1,"shot_type":"景别",'
                  '"camera":"运镜方式","prompt":"英文画面提示词","speaker":"说话人角色名或空字符串",'
                  '"emotion":"语气","dialogue":"台词或空字符串","duration":4}]}')
        char_block = ''
        if bible:
            char_block = '\n'.join(
                f"- {c.get('name')}: 外貌({c.get('appearance', '')}) 衣着({c.get('outfit', '')}) 音色({c.get('voice', '')})"
                for c in bible
            )
        prompt = (
            '你是一名短剧导演。请把下面的剧情片段拆解成 2-4 个镜头的分镜脚本。\n'
            f'剧情片段：{action[:800]}\n'
            '【角色固定设定，所有镜头必须严格遵守，人物外貌与衣着保持一致】\n'
            f'{char_block or "（无）"}\n'
            '要求：\n'
            '1) location 用中文写出场景地点；\n'
            '2) shot_type 从 远景/全景/中景/近景/特写 中选择；\n'
            '3) camera 从 固定/推/拉/摇/移/跟 中选择；\n'
            f'4) prompt 用英文写画面描述，必须包含该镜头角色在设定中的外貌与衣着，'
            f'并统一以画风前缀开头："{self.style_prompt}"；\n'
            '5) speaker 用角色设定中的角色名，该镜头没人说话就输出空字符串；\n'
            '6) emotion 是该镜头的情绪语气，从 平静/愤怒/悲伤/紧张/兴奋/恐惧/冷漠 中选择；\n'
            '7) dialogue 是该镜头中的台词原文，没有台词就输出空字符串；\n'
            '8) duration 为该镜头时长秒数（2-8 之间）。'
        )
        ai = self.qwen.complete_json(prompt, schema)
        if isinstance(ai, dict) and isinstance(ai.get('shots'), list) and ai['shots']:
            return ai
        return None

    def _normalize_shots(self, shots: list) -> list:
        out = []
        for i, s in enumerate(shots):
            if not isinstance(s, dict):
                continue
            duration = s.get('duration')
            try:
                duration = max(2, min(10, int(duration or self.shot_duration)))
            except (TypeError, ValueError):
                duration = self.shot_duration
            out.append({
                'shot': i + 1,
                'shot_type': s.get('shot_type') or '中景',
                'camera': s.get('camera') or '固定',
                'prompt': self._with_style((s.get('prompt') or '').strip()),
                'speaker': self._clean_speaker(s.get('speaker')),
                'emotion': (s.get('emotion') or '平静').strip(),
                'dialogue': self._clean_dialogue(s.get('dialogue')),
                'duration': duration,
            })
        return out or [self._plain_shot('中景', '固定', '', 4)]

    def _with_style(self, prompt: str) -> str:
        """确保每个画面提示词都带统一画风前缀，跨镜头画风一致。"""
        prompt = (prompt or '').strip()
        if not prompt or not self.style_prompt:
            return prompt
        head = self.style_prompt.strip().split(',')[0].strip().lower()
        if not prompt.lower().startswith(head[:12]):
            return f"{self.style_prompt}, {prompt}"
        return prompt

    @classmethod
    def _clean_speaker(cls, s) -> str:
        s = cls._clean_dialogue(s)
        for w in cls.SPEAKER_STOP:
            if w in s:
                return ''
        return s

    @staticmethod
    def _clean_dialogue(d) -> str:
        """把模型可能输出的占位词（如「空字符串」）规范成真正的空台词。"""
        d = (d or '').strip()
        if d in {'', '空字符串', '无', '无台词', '空', 'null', 'none', 'nan', 'NULL', 'None'}:
            return ''
        return d

    def _fallback_scene(self, scene: dict, action: str) -> dict:
        return {
            'scene': scene.get('scene'),
            'chapter_no': scene.get('chapter_no'),
            'location': scene.get('location') or '未定场景',
            'shots': [self._plain_shot('中景', '固定', action, self.shot_duration)],
        }

    @staticmethod
    def _plain_shot(shot_type, camera, prompt, duration):
        return {'shot': 1, 'shot_type': shot_type, 'camera': camera, 'prompt': prompt,
                'speaker': '', 'emotion': '平静', 'dialogue': '', 'duration': duration}
