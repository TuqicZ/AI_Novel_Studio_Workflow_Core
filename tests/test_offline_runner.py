from contextlib import redirect_stderr
import io
import socket
import subprocess
import unittest
from unittest.mock import call, patch

import run_offline


class OfflineRunnerTests(unittest.TestCase):
    def run_suite(self, callback):
        suite = unittest.TestSuite([unittest.FunctionTestCase(callback)])
        output = io.StringIO()
        with patch.object(run_offline.unittest, 'TestLoader') as loader_type:
            loader_type.return_value.discover.side_effect = [suite, unittest.TestSuite()]
            with redirect_stderr(output):
                status = run_offline.main()
            self.assertEqual(loader_type.return_value.discover.call_args_list, [
                call(str(run_offline.ROOT / 'tests'), pattern='test_workflow.py'),
                call(str(run_offline.ROOT / 'tests'), pattern='test_offline_*.py'),
            ])
        return status, output.getvalue()

    def test_success_returns_zero(self):
        status, output = self.run_suite(lambda: None)
        self.assertEqual(status, 0)
        self.assertIn('OK', output)

    def test_assertion_failure_returns_nonzero(self):
        status, output = self.run_suite(lambda: self.fail('expected failure'))
        self.assertEqual(status, 1)
        self.assertIn('expected failure', output)

    def test_swallowed_network_failure_still_fails_the_command(self):
        def attempt_connection():
            try:
                socket.create_connection(('127.0.0.1', 11434))
            except AssertionError:
                pass

        status, output = self.run_suite(attempt_connection)
        self.assertEqual(status, 1)
        self.assertIn('attempted external I/O', output)

    def test_swallowed_subprocess_failure_still_fails_the_command(self):
        def attempt_process():
            try:
                subprocess.run(['offline-test-must-not-start-a-worker'], check=True)
            except AssertionError:
                pass

        status, output = self.run_suite(attempt_process)
        self.assertEqual(status, 1)
        self.assertIn('attempted external I/O', output)

    def test_dns_lookup_is_blocked(self):
        status, output = self.run_suite(lambda: socket.getaddrinfo('localhost', 80))
        self.assertEqual(status, 1)
        self.assertIn('cannot call getaddrinfo', output)

    def test_event_loop_socketpair_is_allowed(self):
        def exchange_wakeup():
            reader, writer = socket.socketpair()
            with reader, writer:
                writer.sendall(b'wakeup')
                self.assertEqual(reader.recv(6), b'wakeup')

        status, output = self.run_suite(exchange_wakeup)
        self.assertEqual(status, 0, output)

    def test_plain_loopback_connections_remain_blocked(self):
        for method in ('connect', 'connect_ex'):
            with self.subTest(method=method):
                def attempt_connection():
                    with socket.socket() as connection:
                        try:
                            getattr(connection, method)(('127.0.0.1', 11434))
                        except AssertionError:
                            pass

                status, output = self.run_suite(attempt_connection)
                self.assertEqual(status, 1)
                self.assertIn('attempted external I/O', output)

    def test_socketpair_failure_does_not_leave_connections_allowed(self):
        def attempt_after_failure():
            with self.assertRaisesRegex(RuntimeError, 'pair failed'):
                socket.socketpair()
            with socket.socket() as connection:
                with self.assertRaises(AssertionError):
                    connection.connect(('127.0.0.1', 11434))

        with patch.object(socket, 'socketpair', side_effect=RuntimeError('pair failed')):
            status, output = self.run_suite(attempt_after_failure)
        self.assertEqual(status, 1)
        self.assertIn('attempted external I/O', output)


if __name__ == '__main__':
    unittest.main()