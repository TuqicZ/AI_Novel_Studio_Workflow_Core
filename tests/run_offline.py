"""Run regression tests without network access, model workers, or FFmpeg."""
from contextlib import ExitStack
from pathlib import Path
import socket
import subprocess
import sys
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    with ExitStack() as stack:
        operations = (
            (socket.socket, 'connect'),
            (socket.socket, 'connect_ex'),
            (socket, 'create_connection'),
            (socket, 'getaddrinfo'),
            (subprocess, 'Popen'),
        )
        guards = [
            stack.enter_context(patch.object(
                target, name,
                side_effect=AssertionError(f'Offline tests cannot call {name}'),
            ))
            for target, name in operations
        ]
        loader = unittest.TestLoader()
        suite = unittest.TestSuite()
        for pattern in ('test_workflow.py', 'test_offline_*.py'):
            suite.addTests(loader.discover(str(ROOT / 'tests'), pattern=pattern))
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        attempted_external_io = any(guard.called for guard in guards)
        if attempted_external_io:
            print('FAIL: an offline test attempted external I/O.', file=sys.stderr)
        return int(not result.wasSuccessful() or attempted_external_io)


if __name__ == '__main__':
    raise SystemExit(main())