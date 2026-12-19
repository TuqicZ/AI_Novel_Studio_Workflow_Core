from pathlib import Path
import tempfile
import unittest

from fastapi.testclient import TestClient

import backend.web.app as web
from database.task_store import TaskStore

STATIC_DIR = Path(__file__).resolve().parents[1] / 'backend' / 'web' / 'static'
EXPECTED_PATHS = {
    '/', '/static/{filename}', '/api/health', '/api/episodes', '/api/books',
    '/api/books/{book_id}', '/api/import', '/api/video', '/api/task/{task_id}', '/api/tasks',
}


class InjectedService:
    def __init__(self, store):
        self.store = store
        self.started = 0
        self.shutdowns = 0
        self.submissions = []

    def start(self):
        self.started += 1

    def shutdown(self):
        self.shutdowns += 1

    def submit(self, kind, inputs, resource_key=None):
        self.submissions.append((kind, inputs, resource_key))
        return 'injected-task'


class WebSplitTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.settings = {'tasks': {'max_workers': 1, 'max_queued': 1}}

    def test_static_page_and_assets_are_served_separately(self):
        application = web.create_app(self.root, self.settings)
        with TestClient(application) as client:
            page = client.get('/')
            self.assertEqual(page.status_code, 200)
            self.assertIn('/static/styles.css', page.text)
            self.assertIn('/static/app.js', page.text)
            for control in ('import-form', 'episode-select', 'video-button', 'import-output', 'video-output',
                            'history-refresh', 'history-summary', 'history-list', 'history-output'):
                self.assertIn(control, page.text)
            styles = client.get('/static/styles.css')
            self.assertEqual(styles.status_code, 200)
            self.assertIn('text/css', styles.headers['content-type'])
            script = client.get('/static/app.js')
            self.assertEqual(script.status_code, 200)
            self.assertIn('javascript', script.headers['content-type'])

    def test_static_route_rejects_traversal_and_missing_assets(self):
        application = web.create_app(self.root, self.settings)
        with TestClient(application) as client:
            self.assertEqual(client.get('/static/missing.css').status_code, 404)
            traversal = client.get('/static/..%2Fapp.py')
            self.assertEqual(traversal.status_code, 404)

    def test_router_registration_covers_existing_api(self):
        application = web.create_app(self.root, self.settings)
        paths = set(application.openapi()['paths'])
        self.assertTrue(EXPECTED_PATHS.issubset(paths), EXPECTED_PATHS - paths)

    def test_injected_task_store_and_database_are_used(self):
        store_path = self.root / 'custom/tasks.sqlite'
        store = TaskStore(store_path)
        database = self.root / 'custom/studio.sqlite'
        application = web.create_app(
            self.root, self.settings, task_store=store, database_path=database,
        )
        with TestClient(application) as client:
            health = client.get('/api/health').json()
            self.assertEqual(health['database'], str(database))
            self.assertEqual(client.get('/api/tasks').json(), [])
            self.assertEqual(client.get('/api/books').json(), [])
        self.assertTrue(store_path.is_file())
        self.assertTrue(database.is_file())
        self.assertFalse((self.root / 'database/tasks.db').exists())

    def test_injected_task_service_keeps_its_own_lifecycle(self):
        store = TaskStore(self.root / 'injected/tasks.db')
        service = InjectedService(store)
        application = web.create_app(self.root, self.settings, task_service=service)
        with TestClient(application) as client:
            response = client.post(
                '/api/import',
                files={'file': ('novel.txt', b'example novel', 'text/plain')},
                data={'book_name': 'Example', 'episodes': '2'},
            )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {'task_id': 'injected-task'})
            self.assertEqual(service.started, 0)
        self.assertEqual(service.shutdowns, 0)
        self.assertEqual(service.submissions[0][0], 'import')
        self.assertEqual(service.submissions[0][1]['book_name'], 'Example')

    def test_frontend_handles_request_failures_without_swallowing(self):
        script = (STATIC_DIR / 'app.js').read_text(encoding='utf-8')
        self.assertNotIn('catch(e){}', script)
        self.assertNotIn('catch (e) {}', script)
        self.assertIn('catch (error)', script)
        self.assertIn('failImport', script)
        self.assertIn('failVideo', script)
        self.assertIn('无法获取任务进度', script)
        self.assertIn('加载分集列表失败', script)
        self.assertIn('/api/tasks/summary', script)
        self.assertIn('/cancel', script)
        self.assertIn('加载任务历史失败', script)
        self.assertIn('操作失败', script)


if __name__ == '__main__':
    unittest.main()
