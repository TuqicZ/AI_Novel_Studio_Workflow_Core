import importlib.util
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient


ROOT = Path(__file__).resolve().parents[1]


class WebTaskTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        (self.root / 'novels/input').mkdir(parents=True)
        (self.root / 'episodes').mkdir()
        spec = importlib.util.spec_from_file_location('offline_web_app', ROOT / 'backend/web/app.py')
        if spec is None or spec.loader is None:
            raise RuntimeError('Cannot load the web application for testing')
        self.module = importlib.util.module_from_spec(spec)
        self.module.__file__ = str(self.root / 'backend/web/app.py')
        modules = patch.dict(sys.modules, {'offline_web_app': self.module})
        modules.start()
        self.addCleanup(modules.stop)
        spec.loader.exec_module(self.module)
        self.assertEqual(self.module.ROOT, self.root)
        self.pending = []
        pending = self.pending

        class QueuedThread:
            def __init__(self, *, target, daemon):
                self.target = target

            def start(self):
                pending.append(self.target)

        threads = patch.object(self.module, 'threading', SimpleNamespace(Thread=QueuedThread))
        threads.start()
        self.addCleanup(threads.stop)
        importer = patch.object(self.module, 'WorkflowImporter', autospec=True)
        pipeline = patch.object(self.module, 'VideoPipeline', autospec=True)
        self.importer = importer.start()
        self.addCleanup(importer.stop)
        self.pipeline = pipeline.start()
        self.addCleanup(pipeline.stop)
        self.client = self.enterContext(TestClient(self.module.app))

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
        self.assertEqual(self.client.get('/api/books').json(), [])
        self.assertEqual(self.client.get('/api/episodes').json(), [])
        self.assertEqual(self.client.get('/api/books/999').status_code, 404)
        self.assertEqual(self.client.get('/api/task/missing').status_code, 404)

    def test_import_transitions_from_queued_through_progress_to_done(self):
        task_id = self.submit_import(episodes='200')
        self.assertEqual(self.task(task_id)['status'], 'queued')
        self.importer.assert_not_called()

        def import_book(path, name, *, episodes, progress):
            self.assertEqual(path, self.root / 'novels/input/novel.txt')
            self.assertEqual(path.read_bytes(), b'example novel')
            self.assertEqual(name, 'Example')
            self.assertEqual(episodes, 100)
            progress(42, 'indexing')
            self.assertEqual(self.module.TASKS[task_id]['progress'], 42)
            self.assertEqual(self.module.TASKS[task_id]['message'], 'indexing')
            return {'book_id': 1, 'chapters': 2}

        self.importer.return_value.run.side_effect = import_book
        self.pending.pop(0)()
        self.importer.assert_called_once_with(self.root)
        state = self.task(task_id)
        self.assertEqual(state['status'], 'done')
        self.assertEqual(state['progress'], 100)
        self.assertEqual(state['result'], {'book_id': 1, 'chapters': 2})
        self.assertIsNone(state['error'])

    def test_import_failure_is_reported_in_task_state(self):
        task_id = self.submit_import()
        self.importer.return_value.run.side_effect = RuntimeError('invalid novel')
        self.pending.pop(0)()
        state = self.task(task_id)
        self.assertEqual(state['status'], 'error')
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
        self.assertEqual(self.module.TASKS, {})

    def test_video_success_exposes_result_and_progress(self):
        task_id = self.submit_video()
        self.assertEqual(self.task(task_id)['status'], 'queued')

        def make_video(path, *, progress):
            self.assertEqual(path, self.root / 'episodes/episode.json')
            progress(80, 'composing')
            self.assertEqual(self.module.TASKS[task_id]['progress'], 80)
            return {'video': str(self.root / 'output/episode.mp4')}

        self.pipeline.return_value.run.side_effect = make_video
        self.pending.pop(0)()
        self.pipeline.assert_called_once_with(self.root)
        state = self.task(task_id)
        self.assertEqual(state['status'], 'done')
        self.assertEqual(state['progress'], 100)
        self.assertEqual(state['result']['video'], str(self.root / 'output/episode.mp4'))

    def test_video_failure_is_reported_in_task_state(self):
        task_id = self.submit_video()
        self.pipeline.return_value.run.side_effect = RuntimeError('generation failed')
        self.pending.pop(0)()
        state = self.task(task_id)
        self.assertEqual(state['status'], 'error')
        self.assertEqual(state['error'], 'generation failed')
        self.assertIsNone(state['result'])

    def test_missing_episode_does_not_queue_a_task(self):
        self.assertEqual(self.client.post('/api/video').status_code, 400)
        response = self.client.post('/api/video', data={'episode': 'missing.json'})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.pending, [])
        self.assertEqual(self.module.TASKS, {})

    def test_queued_tasks_have_distinct_ids_and_independent_results(self):
        first_id = self.submit_import()
        second_id = self.submit_import()
        self.assertNotEqual(first_id, second_id)
        self.importer.return_value.run.return_value = {'book_id': 1}
        self.pending.pop(0)()
        self.assertEqual(self.task(first_id)['status'], 'done')
        self.assertEqual(self.task(second_id)['status'], 'queued')
        self.importer.return_value.run.side_effect = RuntimeError('second task failed')
        self.pending.pop(0)()
        self.assertEqual(self.task(second_id)['status'], 'error')
        self.assertEqual(self.task(first_id)['result'], {'book_id': 1})


if __name__ == '__main__':
    unittest.main()