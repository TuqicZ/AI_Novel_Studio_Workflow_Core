"""Exclusive per-episode execution lock.

A second run for the same episode must not delete or overwrite artifacts while
another run is still active. The lock combines an in-process registry (so two
threads in one test or CLI process fail fast) with a file lock (so a second
process is rejected too).
"""
from __future__ import annotations

import threading
from pathlib import Path

from filelock import FileLock, Timeout

_process_lock = threading.Lock()
_active_paths: set[str] = set()


class EpisodeBusy(RuntimeError):
    """Raised when another run already owns the episode workspace."""


class EpisodeLock:
    def __init__(self, path):
        self.path = str(Path(path).resolve())
        self._file = FileLock(self.path, thread_local=False)
        self._held = False

    def __enter__(self):
        with _process_lock:
            if self.path in _active_paths:
                raise EpisodeBusy(f'该分集已有运行中的任务，拒绝并发执行: {self.path}')
            try:
                self._file.acquire(timeout=0)
            except Timeout as error:
                raise EpisodeBusy(f'另一个进程正在处理该分集: {self.path}') from error
            _active_paths.add(self.path)
            self._held = True
        return self

    def __exit__(self, exc_type, exc, tb):
        with _process_lock:
            if self._held:
                _active_paths.discard(self.path)
                self._file.release()
                self._held = False
        return False
