from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import backend.web.app as web
from backend.task_service import TaskService
from database.task_store import TaskStore
from task_helpers import ManualExecutor


class TaskSummaryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.store = TaskStore(self.root / 'tasks.db')

    def test_store_counts_include_zero_states_and_total(self):
        counts = self.store.counts()
        self.assertEqual(counts, {'queued': 0, 'running': 0, 'succeeded': 0,
                                  'failed': 0, 'interrupted': 0, 'total': 0})
        self.store.create('a', 'import', {})
        self.store.create('b', 'import', {})
        self.store.transition('b', 'running')
        self.store.transition('b', 'succeeded', result={})
        counts = self.store.counts()
        self.assertEqual(counts['queued'], 1)
        self.assertEqual(counts['succeeded'], 1)
        self.assertEqual(counts['total'], 2)

    def test_service_summary_reports_capacity_and_counts(self):
        service = TaskService(self.store, {}, max_workers=2, max_queued=3, history_limit=10)
        summary = service.summary()
        self.assertEqual(summary['capacity'],
                         {'max_workers': 2, 'max_queued': 3, 'history_limit': 10})
        self.assertEqual(summary['states']['total'], 0)

    def test_api_summary_reflects_submitted_and_finished_tasks(self):
        settings = {'tasks': {'max_workers': 1, 'max_queued': 2, 'history_limit': 5}}
        executor = ManualExecutor()
        with patch.object(web, 'WorkflowImporter', autospec=True) as importer:
            application = web.create_app(
                self.root / 'api', settings, executor_factory=lambda **options: executor,
            )
            with TestClient(application) as client:
                initial = client.get('/api/tasks/summary').json()
                self.assertEqual(initial['capacity'],
                                 {'max_workers': 1, 'max_queued': 2, 'history_limit': 5})
                self.assertEqual(initial['states']['total'], 0)
                response = client.post(
                    '/api/import', files={'file': ('novel.txt', b'example novel', 'text/plain')},
                )
                self.assertEqual(response.status_code, 200)
                queued = client.get('/api/tasks/summary').json()
                self.assertEqual(queued['states']['queued'], 1)
                importer.return_value.run.return_value = {'book_id': 1}
                executor.run_next()
                finished = client.get('/api/tasks/summary').json()
                self.assertEqual(finished['states']['succeeded'], 1)
                self.assertEqual(finished['states']['queued'], 0)
                self.assertEqual(finished['states']['total'], 1)


if __name__ == '__main__':
    unittest.main()
