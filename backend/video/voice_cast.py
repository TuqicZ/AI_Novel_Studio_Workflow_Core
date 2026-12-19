"""Persistent book-level voice casting.

Voice assignments are stored per book in ``config/voices_book_<id>.json`` so a
character keeps the same voice across episodes, restarts and shot reordering.
Manual overrides always win, and voice ids are keyed by TTS provider so
switching providers never reuses an incompatible id.
"""
from __future__ import annotations

import json
from pathlib import Path

PROVIDERS = ('edge', 'minimax')


class VoiceCastError(ValueError):
    """Raised when a stored voice mapping cannot be trusted."""


def normalize_name(name) -> str:
    return ' '.join(str(name or '').split())


class VoiceCast:
    def __init__(self, root, book_id, settings, *, provider=None, file_path=None):
        self.book_id = book_id
        self.settings = settings
        self.tts = settings.get('tts', {})
        self.provider = provider or self.tts.get('provider', 'minimax')
        self.pool = [entry for entry in self.tts.get('voice_pool', []) if isinstance(entry, dict)]
        self.path = Path(file_path) if file_path else Path(root) / 'config' / f'voices_book_{book_id}.json'
        self.aliases: dict[str, str] = {}
        self.characters: list[str] = []
        self.warnings: list[str] = []
        self.data = self._load()

    def _load(self) -> dict:
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding='utf-8'))
            except (OSError, json.JSONDecodeError) as error:
                raise VoiceCastError(f'无法读取音色映射文件 {self.path}: {error}') from error
            if not isinstance(data, dict):
                raise VoiceCastError(f'音色映射文件格式无效: {self.path}')
            assignments = data.get('assignments', {})
            overrides = data.get('overrides', {})
            if not isinstance(assignments, dict) or not isinstance(overrides, dict):
                raise VoiceCastError(f'音色映射文件格式无效: {self.path}')
            return {'book_id': data.get('book_id', self.book_id),
                    'provider': data.get('provider', self.provider),
                    'assignments': {normalize_name(k): v for k, v in assignments.items() if normalize_name(k)},
                    'overrides': {normalize_name(k): v for k, v in overrides.items() if normalize_name(k)}}
        return {'book_id': self.book_id, 'provider': self.provider,
                'assignments': {}, 'overrides': {}}

    def register_cast(self, characters=None, aliases=None):
        """Reuse existing character data (names and aliases) instead of display-only names."""
        names = set()
        for item in characters or []:
            if isinstance(item, dict):
                name = normalize_name(item.get('name'))
                if name:
                    names.add(name)
                for alias in item.get('aliases') or []:
                    alias = normalize_name(alias)
                    if name and alias and alias != name:
                        self.aliases[alias] = name
            else:
                name = normalize_name(item)
                if name:
                    names.add(name)
        for alias, canonical in (aliases or {}).items():
            alias, canonical = normalize_name(alias), normalize_name(canonical)
            if alias and canonical and alias != canonical:
                self.aliases[alias] = canonical
        self.characters = sorted(names)

    def canonical(self, speaker) -> str:
        name = normalize_name(speaker)
        return self.aliases.get(name, name)

    def _assign(self, name) -> dict:
        if not self.pool:
            return {}
        used = {entry.get(self.provider) for entry in self.data['assignments'].values()
                if isinstance(entry, dict)}
        if name in self.characters:
            slot = self.characters.index(name)
        else:
            slot = len(self.data['assignments'])
        for offset in range(len(self.pool)):
            entry = self.pool[(slot + offset) % len(self.pool)]
            value = entry.get(self.provider)
            if value and value not in used:
                return dict(entry)
        return dict(self.pool[slot % len(self.pool)])

    def _warn(self, message):
        if message not in self.warnings:
            self.warnings.append(message)

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name(self.path.name + '.tmp')
        payload = {
            'book_id': self.book_id,
            'provider': self.provider,
            'assignments': self.data['assignments'],
            'overrides': self.data.get('overrides', {}),
        }
        temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
        temporary.replace(self.path)

    def set_override(self, speaker, provider, voice_id):
        """Store a manual override for one provider and persist it immediately."""
        name = self.canonical(speaker)
        if not name:
            raise VoiceCastError('不能为空角色设置音色覆盖')
        if provider not in PROVIDERS:
            raise VoiceCastError(f'不支持的语音提供方: {provider!r}')
        voice_id = (voice_id or '').strip()
        if not voice_id:
            raise VoiceCastError('音色覆盖不能为空')
        overrides = self.data.setdefault('overrides', {})
        entry = overrides.get(name)
        if not isinstance(entry, dict):
            entry = {}
        entry[provider] = voice_id
        overrides[name] = entry
        self._save()

    def voice_for(self, speaker) -> dict:
        name = self.canonical(speaker)
        if not name:
            return {}
        assigned = self.data['assignments'].get(name)
        if not isinstance(assigned, dict):
            assigned = self._assign(name)
            self.data['assignments'][name] = assigned
            self._save()
        result = dict(assigned)
        override = self.data.get('overrides', {}).get(name)
        if isinstance(override, dict):
            applied = False
            for key, value in override.items():
                if key in PROVIDERS and isinstance(value, str) and value.strip():
                    result[key] = value.strip()
                    applied = applied or key == self.provider
            if override and not applied:
                self._warn(f'{name} 的音色覆盖没有 {self.provider} 可用音色，已退回音色池分配')
        if self.provider not in PROVIDERS or not result.get(self.provider):
            self._warn(f'{name} 缺少 {self.provider} 可用音色，将使用提供方默认音色')
        return result


def parse_voice_override(spec):
    """Parse ``SPEAKER=PROVIDER:VOICE`` into a validated tuple."""
    if not isinstance(spec, str) or '=' not in spec or ':' not in spec.split('=', 1)[1]:
        raise VoiceCastError(f'Invalid voice override {spec!r}; expected SPEAKER=PROVIDER:VOICE')
    speaker, rest = spec.split('=', 1)
    provider, voice_id = rest.split(':', 1)
    speaker, provider, voice_id = speaker.strip(), provider.strip(), voice_id.strip()
    if not speaker:
        raise VoiceCastError('Voice override requires a speaker name')
    if provider not in PROVIDERS:
        raise VoiceCastError(f'Unsupported voice provider in override: {provider!r}')
    if not voice_id:
        raise VoiceCastError('Voice override requires a non-empty voice id')
    return speaker, provider, voice_id


def build_voice_overrides(specs):
    """Collect repeated ``SPEAKER=PROVIDER:VOICE`` specs into a nested mapping."""
    overrides = {}
    for spec in specs or ():
        speaker, provider, voice_id = parse_voice_override(spec)
        overrides.setdefault(speaker, {})[provider] = voice_id
    return overrides
