from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from backend.task_service import TaskQueueFull, TaskService, TaskServiceUnavailable, task_options
from database.task_store import TaskConflict, TaskStore
from task_helpers import ManualExecutor


class TaskServiceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.store = TaskStore(Path(temporary.name) / 'tasks.db')
        self.executor = ManualExecutor()

    def make_service(self, handler=None, **options):
        options.setdefault('executor_factory', lambda **settings: self.executor)
        service = TaskService(self.store, {'test': handler or (lambda inputs, progress: inputs)}, **options)
        service.start()
        self.addCleanup(service.shutdown)
        return service

    def test_capacity_is_bounded_and_released_after_success(self):
        service = self.make_service(max_workers=1, max_queued=1)
        first = service.submit('test', {'number': 1})
        second = service.submit('test', {'number': 2})
        with self.assertRaises(TaskQueueFull):
            service.submit('test', {})
        self.assertEqual(len(self.store.recent()), 2)
        self.executor.run_next()
        self.assertEqual(self.store.get(first)['state'], 'succeeded')
        service.submit('test', {'number': 3})
        self.executor.run_next()
        self.assertEqual(self.store.get(second)['result'], {'number': 2})

    def test_handler_failure_and_bad_result_release_capacity(self):
        def fail(inputs, progress):
            raise RuntimeError('provider failed')

        service = self.make_service(fail, max_queued=0)
        first = service.submit('test', {})
        with self.assertLogs('tasks', level='WARNING'):
            self.executor.run_next()
        self.assertEqual(self.store.get(first)['state'], 'failed')
        self.assertEqual(self.store.get(first)['error'], 'provider failed')
        service.handlers['test'] = lambda inputs, progress: object()
        second = service.submit('test', {})
        with self.assertLogs('tasks', level='WARNING'):
            self.executor.run_next()
        self.assertEqual(self.store.get(second)['state'], 'failed')
        self.assertIsNone(self.store.get(second)['result'])

    def test_inputs_are_persisted_before_execution(self):
        seen_progress = []

        def handle(inputs, progress):
            progress(42, 'working')
            seen_progress.append(self.store.recent()[0]['progress'])
            return inputs

        service = self.make_service(handle)
        inputs = {'source': 'original.txt'}
        task_id = service.submit('test', inputs)
        inputs['source'] = 'changed.txt'
        self.executor.run_next()
        self.assertEqual(seen_progress, [42])
        self.assertEqual(self.store.get(task_id)['result'], {'source': 'original.txt'})

    def test_duplicate_resource_does_not_leak_capacity(self):
        service = self.make_service(max_workers=1, max_queued=1)
        service.submit('test', {}, resource_key='episode:1')
        with self.assertRaises(TaskConflict):
            service.submit('test', {}, resource_key='episode:1')
        service.submit('test', {}, resource_key='episode:2')
        self.assertEqual(len(self.executor.pending), 2)

    def test_executor_rejection_is_persisted_and_capacity_recovers(self):
        service = self.make_service(max_queued=0)
        with patch.object(self.executor, 'submit', side_effect=RuntimeError('executor stopped')):
            with self.assertRaises(TaskServiceUnavailable):
                service.submit('test', {})
        self.assertEqual(self.store.recent()[0]['state'], 'failed')
        service.submit('test', {})
        self.assertEqual(len(self.executor.pending), 1)

    def test_restart_interrupts_abandoned_records_and_preserves_history(self):
        self.store.create('queued', 'test', {})
        self.store.create('running', 'test', {})
        self.store.transition('running', 'running')
        self.make_service()
        self.assertEqual(self.store.get('queued')['state'], 'interrupted')
        self.assertEqual(self.store.get('running')['state'], 'interrupted')
        self.assertIsNotNone(TaskStore(self.store.path).get('running')['finished_at'])

    def test_second_owner_cannot_interrupt_live_tasks(self):
        service = self.make_service()
        task_id = service.submit('test', {})
        competitor = TaskService(TaskStore(self.store.path), {})
        with self.assertRaises(TaskServiceUnavailable):
            competitor.start()
        self.assertEqual(self.store.get(task_id)['state'], 'queued')
        service.shutdown()
        competitor.start()
        competitor.shutdown()

    def test_shutdown_cancels_pending_tasks_and_rejects_new_work(self):
        service = self.make_service()
        task_id = service.submit('test', {})
        service.shutdown()
        self.assertEqual(self.store.get(task_id)['state'], 'interrupted')
        self.assertFalse(service._futures)
        with self.assertRaises(TaskServiceUnavailable):
            service.submit('test', {})
        service.shutdown()

    def test_invalid_limits_and_options_fail_explicitly(self):
        for options in ({'max_workers': 0}, {'max_workers': 9}, {'max_workers': True},
                        {'max_queued': -1}, {'max_queued': 129}, {'max_queued': 1.5},
                        {'history_limit': -1}, {'history_limit': 100001}, {'history_limit': False}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                TaskService(self.store, {}, **options)
        for settings in ({'tasks': []}, {'tasks': {'worker_count': 2}}):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                task_options(settings)
        self.assertEqual(task_options({}), {'max_workers': 1, 'max_queued': 16, 'history_limit': 500})
        self.assertEqual(task_options({'tasks': {'max_queued': 0}})['max_queued'], 0)
        self.assertEqual(task_options({'tasks': {'history_limit': 0}})['history_limit'], 0)

    def test_unknown_handler_does_not_register_a_task(self):
        service = self.make_service()
        with self.assertRaises(ValueError):
            service.submit('unknown', {})
        self.assertEqual(self.store.recent(), [])

    def test_failed_start_releases_execution_lock(self):
        service = TaskService(self.store, {}, executor_factory=lambda **options: None)
        with patch.object(service.store, 'interrupt_unfinished', side_effect=RuntimeError('unavailable')):
            with self.assertRaisesRegex(RuntimeError, 'unavailable'):
                service.start()
        self.make_service()

    def test_real_threads_respect_worker_limit_and_execute_queued_work(self):
        release = threading.Event()
        two_started = threading.Event()
        all_finished = threading.Event()
        lock = threading.Lock()
        active = 0
        peak = 0
        finished = 0

        def handle(inputs, progress):
            nonlocal active, peak, finished
            with lock:
                active += 1
                peak = max(peak, active)
                if active == 2:
                    two_started.set()
            try:
                if not release.wait(5):
                    raise TimeoutError('Test worker was not released')
                return inputs
            finally:
                with lock:
                    active -= 1
                    finished += 1
                    if finished == 3:
                        all_finished.set()

        service = self.make_service(handle, max_workers=2, max_queued=1,
                                    executor_factory=ThreadPoolExecutor)
        try:
            task_ids = [service.submit('test', {'number': number}) for number in range(3)]
            self.assertTrue(two_started.wait(5))
            with self.assertRaises(TaskQueueFull):
                service.submit('test', {})
            self.assertEqual(self.store.get(task_ids[2])['state'], 'queued')
        finally:
            release.set()
        self.assertTrue(all_finished.wait(5))
        service.shutdown()
        self.assertEqual(peak, 2)
        self.assertTrue(all(self.store.get(task_id)['state'] == 'succeeded' for task_id in task_ids))

    def test_concurrent_submitters_cannot_exceed_admission_capacity(self):
        service = self.make_service(max_workers=1, max_queued=1)
        ready = threading.Barrier(8)

        def submit(number):
            ready.wait(timeout=10)
            try:
                return service.submit('test', {'number': number})
            except TaskQueueFull:
                return None

        with ThreadPoolExecutor(max_workers=8) as callers:
            admitted = [task_id for task_id in callers.map(submit, range(8)) if task_id]
        self.assertEqual(len(admitted), 2)
        self.assertEqual(len(self.store.recent()), 2)
        self.assertEqual(len(self.executor.pending), 2)

    def test_shutdown_waits_for_running_work_and_cancels_only_pending_work(self):
        started = threading.Event()
        release = threading.Event()
        cancelled = threading.Event()

        def handle(inputs, progress):
            started.set()
            if not release.wait(10):
                raise TimeoutError('Test worker was not released')
            return {'completed': True}

        service = self.make_service(handle, max_workers=1, max_queued=1,
                                    executor_factory=ThreadPoolExecutor)
        first = service.submit('test', {})
        self.assertTrue(started.wait(10))
        second = service.submit('test', {})
        service._futures[second].add_done_callback(
            lambda future: cancelled.set() if future.cancelled() else None,
        )
        stopping = threading.Thread(target=service.shutdown)
        stopping.start()
        try:
            self.assertTrue(cancelled.wait(10))
            self.assertTrue(stopping.is_alive())
            with self.assertRaises(TaskServiceUnavailable):
                service.submit('test', {})
        finally:
            release.set()
            stopping.join(timeout=10)
        self.assertFalse(stopping.is_alive())
        self.assertEqual(self.store.get(first)['state'], 'succeeded')
        self.assertEqual(self.store.get(second)['state'], 'interrupted')


if __name__ == '__main__':
    unittest.main()