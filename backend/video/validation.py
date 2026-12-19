"""Pre-generation validation for episodes, resolutions and storyboards.

These checks run before any image, video or speech provider is invoked so that
invalid input fails fast with a clear message instead of producing partial
artifacts or opaque provider errors.
"""
from __future__ import annotations

REQUIRED_SHOT_FIELDS = ('prompt', 'duration')
SHOT_DURATION_LIMITS = (2, 10)


class ContractError(ValueError):
    """Raised when an episode, config or storyboard violates the contract."""


def validate_policy(policy) -> str:
    from .contracts import POLICIES
    if policy not in POLICIES:
        raise ContractError(f'Unknown generation policy: {policy!r}')
    return policy


def validate_resolution(value) -> tuple[int, int]:
    """Accept only ``WIDTHxHEIGHT`` with positive, even, bounded integers."""
    if not isinstance(value, str):
        raise ContractError('video.resolution must be a string like 1280x720')
    parts = value.lower().split('x')
    if len(parts) != 2:
        raise ContractError(f'Invalid video resolution: {value!r}')
    try:
        width, height = (int(part) for part in parts)
    except ValueError as error:
        raise ContractError(f'Invalid video resolution: {value!r}') from error
    if width < 64 or height < 64 or width > 8192 or height > 8192 or width % 2 or height % 2:
        raise ContractError(f'Invalid video resolution: {value!r}')
    return width, height


def validate_episode(episode) -> dict:
    """Check the stable episode fields shared by the importer and the CLI."""
    if not isinstance(episode, dict):
        raise ContractError('Episode must be a JSON object')
    scenes = episode.get('scenes')
    if scenes is not None and not isinstance(scenes, list):
        raise ContractError('Episode scenes must be a list')
    for name in ('book_id', 'episode'):
        value = episode.get(name)
        if value is not None and (isinstance(value, bool) or not isinstance(value, int)):
            raise ContractError(f'Episode {name} must be an integer')
    return episode


def validate_shots(shots) -> list:
    """Validate the storyboard before any image, video or speech generation starts."""
    if not isinstance(shots, list) or not shots:
        raise ContractError('Storyboard must contain at least one shot')
    minimum, maximum = SHOT_DURATION_LIMITS
    for index, shot in enumerate(shots, 1):
        if not isinstance(shot, dict):
            raise ContractError(f'Shot {index} must be a JSON object')
        missing = [name for name in REQUIRED_SHOT_FIELDS if name not in shot]
        if missing:
            raise ContractError(f'Shot {index} is missing required fields: {", ".join(missing)}')
        if not isinstance(shot.get('prompt'), str):
            raise ContractError(f'Shot {index} prompt must be a string')
        duration = shot.get('duration')
        if isinstance(duration, bool) or not isinstance(duration, (int, float)):
            raise ContractError(f'Shot {index} duration must be a number')
        if not minimum <= duration <= maximum:
            raise ContractError(
                f'Shot {index} duration {duration} is outside the {minimum}-{maximum} second range',
            )
        for name in ('speaker', 'emotion', 'dialogue'):
            value = shot.get(name)
            if value is not None and not isinstance(value, str):
                raise ContractError(f'Shot {index} {name} must be a string')
    return shots
