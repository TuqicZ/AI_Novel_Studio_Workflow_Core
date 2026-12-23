from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import backend.web.app as web
from backend.task_service import TaskQueueFull, TaskService
from database.task_store import TaskConflict, TaskStore
from task_helpers import ManualExecutor


class TaskCancelTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.store = TaskStore(self.root / 'tasks.db')
        self.executor = ManualExecutor()
        self.executed = []

        def handler(inputs, progress):
            self.executed.append(inputs)
            return {'ok': True}

        self.service = TaskService(
            self.store, {'import': handler}, max_workers=1, max_queued=0,
            executor_factory=lambda **options: self.executor,
        )
        self.service.start()
        self.addCleanup(self.service.shutdown)

    def test_cancel_queued_task_marks_it_interrupted_and_skips_handler(self):
        task_id = self.service.submit('import', {'path': 'x'})
        self.assertTrue(self.service.cancel(task_id))
        task = self.store.get(task_id)
        self.assertEqual(task['state'], 'interrupted')
        self.assertIn('Cancelled', task['error'])
        self.executor.run_next()
        self.assertEqual(self.executed, [])
        self.assertEqual(self.store.get(task_id)['state'], 'interrupted')

    def test_cancel_releases_admission_capacity(self):
        first = self.service.submit('import', {'path': 'x'})
        with self.assertRaises(TaskQueueFull):
            self.service.submit('import', {'path': 'y'})
        self.assertTrue(self.service.cancel(first))
        second = self.service.submit('import', {'path': 'z'})
        self.assertNotEqual(second, first)

    def test_cancel_running_task_is_rejected(self):
        task_id = self.service.submit('import', {'path': 'x'})
        self.store.transition(task_id, 'running')
        with self.assertRaises(TaskConflict):
            self.service.cancel(task_id)
        self.assertEqual(self.store.get(task_id)['state'], 'running')

    def test_cancel_terminal_and_missing_tasks(self):
        task_id = self.service.submit('import', {'path': 'x'})
        self.executor.run_next()
        self.assertEqual(self.store.get(task_id)['state'], 'succeeded')
        with self.assertRaises(TaskConflict):
            self.service.cancel(task_id)
        self.assertFalse(self.service.cancel('missing'))

    def test_execution_skips_task_cancelled_after_state_read(self):
        task_id = self.service.submit('import', {'path': 'x'})
        original_get = self.store.get
        stale_snapshot = original_get(task_id)

        def stale_get(identifier):
            if identifier == task_id:
                return stale_snapshot
            return original_get(identifier)

        self.assertTrue(self.service.cancel(task_id))
        with patch.object(self.store, 'get', side_effect=stale_get):
            self.service._execute(task_id)
        self.assertEqual(self.executed, [])
        self.assertEqual(self.store.get(task_id)['state'], 'interrupted')

    def test_handler_failure_after_task_became_terminal_is_not_fatal(self):
        task_id = self.service.submit('import', {'path': 'x'})
        original_transition = self.store.transition

        def failing_transition(identifier, state, **options):
            if state == 'failed':
                raise ValueError('already terminal')
            return original_transition(identifier, state, **options)

        with patch.object(self.service, 'handlers',
                          {'import': lambda inputs, progress: 1 / 0, }), \
                patch.object(self.store, 'transition', side_effect=failing_transition):
            with self.assertLogs('tasks', level='INFO') as logs:
                self.service._execute(task_id)
        self.assertTrue(any('already terminal' in line or 'not recorded' in line
                            for line in logs.output))
        self.assertEqual(self.store.get(task_id)['state'], 'running')


class TaskCancelApiTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.executor = ManualExecutor()
        importer = patch.object(web, 'WorkflowImporter', autospec=True)
        self.importer = importer.start()
        self.addCleanup(importer.stop)
        application = web.create_app(
            self.root, {'tasks': {'max_workers': 1, 'max_queued': 1}},
            executor_factory=lambda **options: self.executor,
        )
        self.client = self.enterContext(TestClient(application))

    def test_cancel_endpoint_transitions_queued_task_and_rejects_repeat(self):
        response = self.client.post(
            '/api/import', files={'file': ('novel.txt', b'example novel', 'text/plain')},
        )
        task_id = response.json()['task_id']
        cancelled = self.client.post(f'/api/task/{task_id}/cancel')
        self.assertEqual(cancelled.status_code, 200)
        self.assertEqual(cancelled.json(), {'cancelled': True, 'task_id': task_id})
        state = self.client.get(f'/api/task/{task_id}').json()
        self.assertEqual(state['state'], 'interrupted')
        self.assertEqual(state['status'], 'error')
        self.assertEqual(self.client.post(f'/api/task/{task_id}/cancel').status_code, 409)
        self.assertEqual(self.client.post('/api/task/missing/cancel').status_code, 404)


if __name__ == '__main__':
    unittest.main()
