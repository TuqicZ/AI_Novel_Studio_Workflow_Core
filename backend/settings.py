"""Load and validate config/settings.json without silently accepting typos."""
from __future__ import annotations

import json
from pathlib import Path


class SettingsError(ValueError):
    """Raised when the settings file is unreadable or structurally invalid."""


SECTION_KEYS = ('tasks', 'ollama', 'workflow', 'director', 'video',
                'comfyui', 'svd', 'sdxl', 'tts', 'ffmpeg')


def load_settings(root, path=None) -> dict:
    """Read a settings JSON object; a missing file yields an empty mapping."""
    target = Path(path) if path else Path(root) / 'config/settings.json'
    if not target.exists():
        return {}
    try:
        data = json.loads(target.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError) as error:
        raise SettingsError(f'无法读取配置文件 {target}: {error}') from error
    if not isinstance(data, dict):
        raise SettingsError('配置文件必须是 JSON 对象')
    return data


def validate_settings(data) -> dict:
    """Validate the known section types while allowing unknown extra keys."""
    if not isinstance(data, dict):
        raise SettingsError('配置必须是 JSON 对象')
    for section in SECTION_KEYS:
        if section in data and not isinstance(data[section], dict):
            raise SettingsError(f'配置段 {section} 必须是 JSON 对象')
    candidates = data.get('encoding_candidates')
    if candidates is not None and (
            not isinstance(candidates, list)
            or not all(isinstance(item, str) for item in candidates)):
        raise SettingsError('encoding_candidates 必须是字符串列表')
    return data
