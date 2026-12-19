"""Versioned episode JSON contract and backwards-compatible normalization.

Episode files written by the importer now carry ``schema_version``. Legacy
files without the field are treated as version 0 and upgraded in memory when
read, so existing ``episodes/*.json`` files keep working without rewrites.
"""
from __future__ import annotations

EPISODE_SCHEMA_VERSION = 1


class EpisodeSchemaError(ValueError):
    """Raised when an episode document cannot be normalized safely."""


def normalize_episode(data) -> dict:
    """Return a copy upgraded to the current schema without mutating the input."""
    if not isinstance(data, dict):
        raise EpisodeSchemaError('Episode must be a JSON object')
    version = data.get('schema_version', 0)
    if isinstance(version, bool) or not isinstance(version, int) or version < 0:
        raise EpisodeSchemaError(f'Invalid episode schema_version: {version!r}')
    if version > EPISODE_SCHEMA_VERSION:
        raise EpisodeSchemaError(
            f'Unsupported episode schema_version {version}; '
            f'this version supports up to {EPISODE_SCHEMA_VERSION}',
        )
    normalized = dict(data)
    normalized['schema_version'] = EPISODE_SCHEMA_VERSION
    normalized.setdefault('book_id', 0)
    normalized.setdefault('episode', 1)
    normalized.setdefault('scenes', [])
    normalized.setdefault('characters', [])
    if not isinstance(normalized['scenes'], list):
        raise EpisodeSchemaError('Episode scenes must be a list')
    return normalized


def describe_migrations() -> dict:
    """Document what the version 0 → 1 normalization adds."""
    return {
        0: 'legacy episodes without schema_version gain default book_id/episode/scenes/characters',
    }
