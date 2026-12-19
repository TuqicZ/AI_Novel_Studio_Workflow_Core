from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import backend.web.app as web
from database.db import connect
from database.task_store import TaskStore
from task_helpers import ManualExecutor


class TaskDeleteApiTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.settings = {'tasks': {'max_workers': 1, 'max_queued': 1, 'history_limit': 2}}
        self.executor = ManualExecutor()
        importer = patch.object(web, 'WorkflowImporter', autospec=True)
        self.importer = importer.start()
        self.addCleanup(importer.stop)
        self.application = web.create_app(
            self.root, self.settings, executor_factory=lambda **options: self.executor,
        )
        self.client = self.enterContext(TestClient(self.application))
        self.store = self.application.state.task_store

    def submit_import(self):
        response = self.client.post(
            '/api/import', files={'file': ('novel.txt', b'example novel', 'text/plain')},
            data={'book_name': 'Example'},
        )
        self.assertEqual(response.status_code, 200)
        return response.json()['task_id']

    def test_delete_rejects_active_task_then_removes_finished_task(self):
        task_id = self.submit_import()
        conflict = self.client.delete(f'/api/task/{task_id}')
        self.assertEqual(conflict.status_code, 409)
        self.assertIn('error', conflict.json())
        self.assertEqual(self.client.get(f'/api/task/{task_id}').status_code, 200)

        self.importer.return_value.run.return_value = {'book_id': 1}
        self.executor.run_next()
        deleted = self.client.delete(f'/api/task/{task_id}')
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(deleted.json(), {'deleted': True, 'task_id': task_id})
        self.assertEqual(self.client.get(f'/api/task/{task_id}').status_code, 404)
        self.assertFalse(any(task['task_id'] == task_id for task in self.client.get('/api/tasks').json()))

    def test_delete_missing_task_returns_404(self):
        response = self.client.delete('/api/task/missing-task')
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json(), {'error': 'task not found'})

    def test_startup_prunes_history_beyond_configured_limit(self):
        root = self.root / 'retention'
        store = TaskStore(root / 'database/tasks.db')
        for index in range(5):
            task_id = f'old{index}'
            store.create(task_id, 'import', {'path': 'x'})
            store.transition(task_id, 'running')
            store.transition(task_id, 'succeeded', result={'index': index})
        with connect(store.path) as connection:
            for index in range(5):
                connection.execute(
                    'UPDATE background_tasks SET created_at=? WHERE task_id=?',
                    (f'2026-01-01T00:00:0{index}+00:00', f'old{index}'),
                )
        application = web.create_app(
            root, self.settings, executor_factory=lambda **options: ManualExecutor(),
        )
        with TestClient(application) as client:
            history = client.get('/api/tasks?limit=100').json()
        self.assertEqual({task['task_id'] for task in history}, {'old3', 'old4'})


if __name__ == '__main__':
    unittest.main()
