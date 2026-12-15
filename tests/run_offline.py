"""Run regression tests without network access, model workers, or FFmpeg."""
from contextlib import ExitStack
from pathlib import Path
import socket
import subprocess
import sys
import threading
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    # Windows 事件循环通过 socketpair 唤醒线程；豁免仅限当前线程的创建过程。
    state = threading.local()
    original_socketpair = socket.socketpair

    def local_socketpair(*arguments, **options):
        previous = getattr(state, 'creating_socketpair', False)
        state.creating_socketpair = True
        try:
            return original_socketpair(*arguments, **options)
        finally:
            state.creating_socketpair = previous

    with ExitStack() as stack:
        stack.enter_context(patch.object(socket, 'socketpair', new=local_socketpair))
        operations = (
            (socket.socket, 'connect'),
            (socket.socket, 'connect_ex'),
            (socket, 'create_connection'),
            (socket, 'getaddrinfo'),
            (subprocess, 'Popen'),
        )
        guards = []
        for target, name in operations:
            guard = Mock(side_effect=AssertionError(f'Offline tests cannot call {name}'))
            replacement = guard
            if target is socket.socket:
                original = getattr(target, name)

                def guarded_connection(connection, *arguments, _original=original, _guard=guard, **options):
                    if getattr(state, 'creating_socketpair', False):
                        return _original(connection, *arguments, **options)
                    return _guard(connection, *arguments, **options)

                replacement = guarded_connection
            stack.enter_context(patch.object(target, name, new=replacement))
            guards.append(guard)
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