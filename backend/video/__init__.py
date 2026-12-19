from __future__ import annotations
# AI 短剧视频生产流水线：导演 Agent → 分镜脚本 → 画面(ComfyUI) + 配音(TTS) → FFmpeg 合成

from .contracts import DEGRADE, STRICT, StageFailed, StageOutcome
from .episode_lock import EpisodeBusy, EpisodeLock
from .tts import TTSError, resolve_provider_chain
from .validation import ContractError
from .voice_cast import (
    VoiceCast, VoiceCastError, build_voice_overrides, parse_voice_override,
)

__all__ = [
    'ContractError', 'DEGRADE', 'EpisodeBusy', 'EpisodeLock', 'STRICT',
    'StageFailed', 'StageOutcome', 'TTSError', 'VoiceCast', 'VoiceCastError',
    'build_voice_overrides', 'parse_voice_override', 'resolve_provider_chain',
]
