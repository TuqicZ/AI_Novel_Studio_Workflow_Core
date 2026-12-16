import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
import backend.web.app as web
from backend.task_service import TaskServiceUnavailable
from backend.workflow.importer import WorkflowImporter
from database.task_store import TaskStore
from task_helpers import ManualExecutor


class WebTaskTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.settings = {'tasks': {'max_workers': 1, 'max_queued': 1}}
        self.executor = ManualExecutor()
        self.pending = self.executor.pending
        importer = patch.object(web, 'WorkflowImporter', autospec=True)
        pipeline = patch.object(web, 'VideoPipeline', autospec=True)
        self.importer = importer.start()
        self.addCleanup(importer.stop)
        self.pipeline = pipeline.start()
        self.addCleanup(pipeline.stop)
        self.application = web.create_app(self.root, self.settings, executor_factory=lambda **options: self.executor)
        self.client = self.enterContext(TestClient(self.application))
        self.store = self.application.state.task_store

    def submit_import(self, episodes='2'):
        response = self.client.post(
            '/api/import', files={'file': ('novel.txt', b'example novel', 'text/plain')},
            data={'book_name': 'Example', 'episodes': episodes},
        )
        self.assertEqual(response.status_code, 200)
        return response.json()['task_id']

    def submit_video(self):
        (self.root / 'episodes/episode.json').write_text(
            json.dumps({'book_id': 1, 'episode': 1, 'scenes': []}), encoding='utf-8',
        )
        response = self.client.post('/api/video', data={'episode': 'episode.json'})
        self.assertEqual(response.status_code, 200)
        return response.json()['task_id']

    def task(self, task_id):
        response = self.client.get(f'/api/task/{task_id}')
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_health_and_empty_catalog_use_temporary_database(self):
        health = self.client.get('/api/health').json()
        self.assertEqual(health['status'], 'ok')
        self.assertEqual(Path(health['database']), self.root / 'database/studio.db')
        self.assertTrue(Path(health['database']).is_file())
        self.assertNotEqual(self.store.path, Path(health['database']))
        self.assertEqual(self.client.get('/api/books').json(), [])
        self.assertEqual(self.client.get('/api/episodes').json(), [])
        self.assertEqual(self.client.get('/api/tasks').json(), [])
        self.assertEqual(self.client.get('/api/books/999').status_code, 404)
        self.assertEqual(self.client.get('/api/task/missing').status_code, 404)

    def test_import_transitions_from_queued_through_progress_to_done(self):
        task_id = self.submit_import(episodes='200')
        self.assertEqual(self.task(task_id)['status'], 'queued')
        self.importer.assert_not_called()

        def import_book(path, name, *, episodes, progress):
            self.assertEqual(path.parent, self.root / 'novels/input')
            self.assertTrue(path.name.endswith('_novel.txt'))
            self.assertEqual(path.read_bytes(), b'example novel')
            self.assertEqual(name, 'Example')
            self.assertEqual(episodes, 100)
            progress(42, 'indexing')
            self.assertEqual(self.store.get(task_id)['state'], 'running')
            self.assertEqual(self.store.get(task_id)['progress'], 42)
            self.assertEqual(self.store.get(task_id)['message'], 'indexing')
            return {'book_id': 1, 'chapters': 2}

        self.importer.return_value.run.side_effect = import_book
        self.executor.run_next()
        self.importer.assert_called_once_with(self.root, settings=self.settings)
        state = self.task(task_id)
        self.assertEqual(state['status'], 'done')
        self.assertEqual(state['state'], 'succeeded')
        self.assertEqual(state['progress'], 100)
        self.assertEqual(state['result'], {'book_id': 1, 'chapters': 2})
        self.assertIsNone(state['error'])

    def test_import_failure_is_reported_in_task_state(self):
        task_id = self.submit_import()
        self.importer.return_value.run.side_effect = RuntimeError('invalid novel')
        with self.assertLogs('tasks', level='WARNING'):
            self.executor.run_next()
        state = self.task(task_id)
        self.assertEqual(state['status'], 'error')
        self.assertEqual(state['state'], 'failed')
        self.assertEqual(state['error'], 'invalid novel')
        self.assertIsNone(state['result'])

    def test_invalid_import_parameters_do_not_queue_a_task(self):
        response = self.client.post('/api/import', data={'episodes': '2'})
        self.assertEqual(response.status_code, 422)
        response = self.client.post(
            '/api/import', files={'file': ('novel.txt', b'example')},
            data={'episodes': 'not-a-number'},
        )
        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.pending, [])
        self.assertEqual(self.store.recent(), [])

    def test_video_success_exposes_result_and_progress(self):
        task_id = self.submit_video()
        self.assertEqual(self.task(task_id)['status'], 'queued')

        def make_video(path, *, progress):
            self.assertEqual(path, self.root / 'episodes/episode.json')
            progress(80, 'composing')
            self.assertEqual(self.store.get(task_id)['progress'], 80)
            return {'video': str(self.root / 'output/episode.mp4')}

        self.pipeline.return_value.run.side_effect = make_video
        self.executor.run_next()
        self.pipeline.assert_called_once_with(self.root, settings=self.settings)
        state = self.task(task_id)
        self.assertEqual(state['status'], 'done')
        self.assertEqual(state['progress'], 100)
        self.assertEqual(state['result']['video'], str(self.root / 'output/episode.mp4'))

    def test_video_failure_is_reported_in_task_state(self):
        task_id = self.submit_video()
        self.pipeline.return_value.run.side_effect = RuntimeError('generation failed')
        with self.assertLogs('tasks', level='WARNING'):
            self.executor.run_next()
        state = self.task(task_id)
        self.assertEqual(state['status'], 'error')
        self.assertEqual(state['error'], 'generation failed')
        self.assertIsNone(state['result'])

    def test_missing_episode_does_not_queue_a_task(self):
        self.assertEqual(self.client.post('/api/video').status_code, 400)
        response = self.client.post('/api/video', data={'episode': 'missing.json'})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.pending, [])
        self.assertEqual(self.store.recent(), [])

    def test_queued_tasks_have_distinct_ids_and_independent_results(self):
        first_id = self.submit_import()
        second_id = self.submit_import()
        self.assertNotEqual(first_id, second_id)
        self.importer.return_value.run.return_value = {'book_id': 1}
        self.executor.run_next()
        self.assertEqual(self.task(first_id)['status'], 'done')
        self.assertEqual(self.task(second_id)['status'], 'queued')
        self.importer.return_value.run.side_effect = RuntimeError('second task failed')
        with self.assertLogs('tasks', level='WARNING'):
            self.executor.run_next()
        self.assertEqual(self.task(second_id)['status'], 'error')
        self.assertEqual(self.task(first_id)['result'], {'book_id': 1})

    def test_queue_full_returns_429_without_leaving_an_upload(self):
        self.submit_import()
        self.submit_import()
        before = set((self.root / 'novels/input').iterdir())
        response = self.client.post('/api/import', files={'file': ('rejected.txt', b'rejected')})
        self.assertEqual(response.status_code, 429)
        self.assertIn('error', response.json())
        self.assertIn('Retry-After', response.headers)
        self.assertEqual(set((self.root / 'novels/input').iterdir()), before)
        self.assertEqual(len(self.store.recent()), 2)

    def test_duplicate_episode_returns_409_without_consuming_queue_capacity(self):
        self.submit_video()
        response = self.client.post('/api/video', data={'episode': 'episode.json'})
        self.assertEqual(response.status_code, 409)
        self.submit_import()
        self.assertEqual(len(self.pending), 2)

    def test_same_filename_uploads_have_distinct_persistent_inputs(self):
        first = self.submit_import()
        response = self.client.post('/api/import', files={'file': ('novel.txt', b'different content')})
        self.assertEqual(response.status_code, 200)
        second = response.json()['task_id']
        first_input = self.task(first)['input']
        second_input = self.task(second)['input']
        self.assertNotEqual(first_input['path'], second_input['path'])
        self.assertEqual(Path(first_input['path']).read_bytes(), b'example novel')
        self.assertEqual(Path(second_input['path']).read_bytes(), b'different content')
        self.assertEqual(second_input['book_name'], 'novel')

    def test_history_exposes_timestamps_and_validates_limit(self):
        task_id = self.submit_import()
        history = self.client.get('/api/tasks?limit=1').json()
        self.assertEqual(history[0]['task_id'], task_id)
        self.assertIsNotNone(history[0]['created_at'])
        self.assertIsNone(history[0]['finished_at'])
        for limit in (0, 101):
            self.assertEqual(self.client.get(f'/api/tasks?limit={limit}').status_code, 422)

    def test_application_factory_has_no_filesystem_side_effects(self):
        absent = self.root / 'not-started'
        web.create_app(absent, self.settings)
        self.assertFalse(absent.exists())

    def test_second_application_cannot_take_over_active_tasks(self):
        task_id = self.submit_import()
        with self.assertRaises(TaskServiceUnavailable):
            with TestClient(web.create_app(self.root, self.settings)):
                self.fail('A second executor started')
        self.assertEqual(self.task(task_id)['state'], 'queued')

    def test_restart_preserves_success_and_marks_abandoned_work_interrupted(self):
        root = self.root / 'restart'
        executor = ManualExecutor()
        first_app = web.create_app(root, self.settings, executor_factory=lambda **options: executor)
        with TestClient(first_app) as client:
            self.importer.return_value.run.return_value = {'book_id': 1}
            response = client.post('/api/import', files={'file': ('novel.txt', b'example')})
            finished_id = response.json()['task_id']
            executor.run_next()
        store = TaskStore(root / 'database/tasks.db')
        store.create('abandoned', 'import', {'path': 'original.txt'})
        store.transition('abandoned', 'running')
        with TestClient(web.create_app(root, self.settings)) as client:
            self.assertEqual(client.get('/api/task/' + finished_id).json()['result'], {'book_id': 1})
            interrupted = client.get('/api/task/abandoned').json()
            self.assertEqual(interrupted['state'], 'interrupted')
            self.assertEqual(interrupted['status'], 'error')
            self.assertIsNotNone(interrupted['finished_at'])
            self.assertTrue(interrupted['error'])

    def test_real_import_progress_does_not_conflict_with_core_transactions(self):
        root = self.root / 'real-import'
        executor = ManualExecutor()
        settings = {'encoding_candidates': ['utf-8'], 'ollama': {'enabled': False},
                    'workflow': {'max_summary_chars': 200, 'episode_chapters': 2}}
        application = web.create_app(root, settings, executor_factory=lambda **options: executor)
        content = '\u7b2c\u4e00\u7ae0 \u5f00\u59cb\n\u4eba\u7269\u51fa\u73b0\u3002\n\u7b2c\u4e8c\u7ae0 \u540e\u7eed\n\u7ee7\u7eed\u524d\u8fdb\u3002'
        with patch.object(web, 'WorkflowImporter', WorkflowImporter), TestClient(application) as client:
            response = client.post('/api/import', files={'file': ('novel.txt', content.encode('utf-8'))})
            self.assertEqual(response.status_code, 200)
            executor.run_next()
            task = client.get('/api/task/' + response.json()['task_id']).json()
            self.assertEqual(task['status'], 'done', task)
            self.assertEqual(task['result']['chapters'], 2)


if __name__ == '__main__':
    unittest.main()