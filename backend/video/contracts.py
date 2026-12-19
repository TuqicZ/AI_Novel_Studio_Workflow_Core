"""Generator protocols and structured stage outcomes.

The video pipeline depends only on these small interfaces, so tests and
embedders can inject deterministic fakes without importing torch or loading
model weights. Every generated stage is reported with an explicit status
(``success``/``degraded``/``skipped``/``failed``) so the API and UI can show
what provider actually produced the result and why a fallback happened.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable

DEGRADE = 'degrade'
STRICT = 'strict'
POLICIES = (DEGRADE, STRICT)
STAGE_STATUSES = ('success', 'degraded', 'skipped', 'failed')


class StageFailed(RuntimeError):
    """Raised under the strict policy when a stage degrades or fails."""

    def __init__(self, outcome: 'StageOutcome'):
        super().__init__(
            f'{outcome.stage} stage for shot {outcome.shot} failed: {outcome.reason}',
        )
        self.outcome = outcome


@dataclass(frozen=True)
class StageOutcome:
    """One stage result, kept separate from log messages so callers can inspect it."""

    stage: str
    status: str
    provider: str = ''
    shot: int | None = None
    reason: str = ''
    artifact: str | None = None

    def as_dict(self) -> dict:
        return {
            'stage': self.stage,
            'status': self.status,
            'provider': self.provider,
            'shot': self.shot,
            'reason': self.reason,
            'artifact': self.artifact,
        }


@runtime_checkable
class Director(Protocol):
    def direct_episode(self, episode: dict) -> dict:
        ...


@runtime_checkable
class ImageGenerator(Protocol):
    def available(self) -> bool:
        ...

    def generate(self, prompt: str, destination: Path, *, negative: str | None = None,
                 width: int = 1024, height: int = 576, seed: int | None = None) -> Path:
        ...


@runtime_checkable
class VideoGenerator(Protocol):
    def available(self) -> bool:
        ...

    def generate(self, image_path: Path, destination: Path, *, seed: int | None = None) -> Path:
        ...


@runtime_checkable
class SpeechSynthesizer(Protocol):
    def synthesize(self, text: str, destination: Path, voice: dict | None = None,
                   speed: float = 1.0) -> Path | None:
        ...


@runtime_checkable
class VideoComposer(Protocol):
    def compose(self, shots: list, frames_map: dict, audio_map: dict, workdir: Path,
                destination: Path, progress=None, clips_map: dict | None = None) -> Path:
        ...