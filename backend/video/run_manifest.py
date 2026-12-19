"""Per-episode resume manifest with content fingerprints.

The manifest records which shot stages already succeeded, the fingerprint of
the inputs that produced them and the artifact path. A later run reuses an
artifact only when the fingerprint matches and the file still exists, so
changing prompts, models or key parameters invalidates the right entries.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

MANIFEST_VERSION = 1


def fingerprint(payload) -> str:
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(encoded.encode('utf-8')).hexdigest()


class RunManifest:
    def __init__(self, outdir):
        self.outdir = Path(outdir)
        self.path = self.outdir / 'manifest.json'
        self.data = self._load()

    def _blank(self):
        return {'version': MANIFEST_VERSION, 'script': {}, 'shots': {}}

    def _load(self):
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding='utf-8'))
            except (OSError, json.JSONDecodeError):
                data = None
            if (isinstance(data, dict) and data.get('version') == MANIFEST_VERSION
                    and isinstance(data.get('shots', {}), dict)
                    and isinstance(data.get('script', {}), dict)):
                data.setdefault('script', {})
                data.setdefault('shots', {})
                return data
        return self._blank()

    def reset(self):
        self.data = self._blank()
        self.save()

    def save(self):
        self.outdir.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name(self.path.name + '.tmp')
        temporary.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding='utf-8')
        temporary.replace(self.path)

    def _entry(self, shot, stage):
        shots = self.data.setdefault('shots', {})
        shot_entry = shots.setdefault(str(shot), {})
        if not isinstance(shot_entry, dict):
            shot_entry = {}
            shots[str(shot)] = shot_entry
        entry = shot_entry.get(stage)
        if not isinstance(entry, dict):
            entry = {}
            shot_entry[stage] = entry
        return entry

    def _existing(self, entry, expected_fingerprint):
        if entry.get('fingerprint') != expected_fingerprint:
            return None
        relative = entry.get('path')
        if not isinstance(relative, str) or not relative:
            return None
        target = self.outdir / relative
        try:
            if target.is_file() and target.stat().st_size > 0:
                return target
        except OSError:
            return None
        return None

    def reusable_script(self, expected_fingerprint):
        return self._existing(self.data.get('script', {}), expected_fingerprint)

    def record_script(self, expected_fingerprint, path, provider):
        relative = self._relative(path)
        self.data['script'] = {'fingerprint': expected_fingerprint, 'path': relative,
                               'provider': provider}
        self.save()

    def reusable_stage(self, shot, stage, expected_fingerprint):
        return self._existing(self._entry(shot, stage), expected_fingerprint)

    def record_stage(self, shot, stage, expected_fingerprint, path, provider):
        entry = self._entry(shot, stage)
        entry.update({'fingerprint': expected_fingerprint, 'path': self._relative(path),
                      'provider': provider, 'status': 'succeeded'})
        self.save()

    def forget_stage(self, shot, stage):
        shots = self.data.get('shots', {})
        shot_entry = shots.get(str(shot))
        if isinstance(shot_entry, dict):
            shot_entry.pop(stage, None)
            self.save()

    def _relative(self, path):
        path = Path(path)
        try:
            return path.resolve().relative_to(self.outdir.resolve()).as_posix()
        except ValueError:
            return path.as_posix()
