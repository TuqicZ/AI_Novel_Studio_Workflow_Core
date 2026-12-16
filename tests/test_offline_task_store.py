from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest

from database.db import connect, init_db
from database.task_store import TaskConflict, TaskStore


class TaskStoreTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / 'studio.db'
        self.store = TaskStore(self.path)

    def test_records_and_results_survive_reopening(self):
        self.store.create('task', 'import', {'source': 'novel.txt'})
        self.store.transition('task', 'running')
        self.store.transition('task', 'succeeded', result={'book_id': 1})
        restored = TaskStore(self.path).get('task')
        self.assertEqual(restored['input'], {'source': 'novel.txt'})
        self.assertEqual(restored['result'], {'book_id': 1})
        self.assertEqual(restored['state'], 'succeeded')
        self.assertEqual(restored['progress'], 100)
        for name in ('created_at', 'updated_at', 'started_at', 'finished_at'):
            self.assertIsNotNone(restored[name])

    def test_illegal_transitions_leave_state_unchanged(self):
        self.store.create('task', 'video', {})
        for state in ('queued', 'unknown', 'succeeded'):
            with self.subTest(state=state), self.assertRaises(ValueError):
                self.store.transition('task', state)
        self.assertEqual(self.store.get('task')['state'], 'queued')
        self.store.transition('task', 'running')
        self.store.transition('task', 'failed', error='worker failed')
        with self.assertRaises(ValueError):
            self.store.transition('task', 'running')
        self.assertEqual(self.store.get('task')['error'], 'worker failed')

    def test_progress_is_bounded_monotonic_and_running_only(self):
        self.store.create('task', 'import', {})
        self.assertFalse(self.store.progress('task', 50, 'too early'))
        self.store.transition('task', 'running')
        for value, expected in ((-5, 0), (42, 42), (12, 42), (150, 100)):
            self.assertTrue(self.store.progress('task', value, 'progress'))
            self.assertEqual(self.store.get('task')['progress'], expected)
        self.store.transition('task', 'succeeded')
        self.assertFalse(self.store.progress('task', 1, 'too late'))

    def test_recovery_marks_only_unfinished_tasks_interrupted(self):
        for name in ('queued', 'running', 'finished'):
            self.store.create(name, 'video', {})
        self.store.transition('running', 'running')
        self.store.transition('finished', 'running')
        self.store.transition('finished', 'succeeded', result={'video': 'done.mp4'})
        self.assertEqual(self.store.interrupt_unfinished('previous process stopped'), 2)
        for name in ('queued', 'running'):
            task = self.store.get(name)
            self.assertEqual(task['state'], 'interrupted')
            self.assertEqual(task['error'], 'previous process stopped')
            self.assertIsNotNone(task['finished_at'])
        self.assertEqual(self.store.get('finished')['result'], {'video': 'done.mp4'})
        self.assertEqual(self.store.interrupt_unfinished('again'), 0)

    def test_active_resource_is_unique_until_task_finishes(self):
        self.store.create('first', 'video', {}, resource_key='episode:1')
        with self.assertRaises(TaskConflict):
            self.store.create('second', 'video', {}, resource_key='episode:1')
        self.assertIsNone(self.store.get('second'))
        self.store.transition('first', 'failed', error='cancelled before start')
        self.store.create('second', 'video', {}, resource_key='episode:1')
        self.assertEqual(self.store.get('second')['state'], 'queued')

    def test_concurrent_resource_reservations_have_one_winner(self):
        def reserve(number):
            try:
                TaskStore(self.path).create(str(number), 'video', {}, resource_key='episode:1')
                return True
            except TaskConflict:
                return False

        with ThreadPoolExecutor(max_workers=4) as executor:
            winners = list(executor.map(reserve, range(8)))
        self.assertEqual(sum(winners), 1)
        self.assertEqual(len(self.store.recent()), 1)

    def test_unknown_task_and_history_limit_validation(self):
        self.assertIsNone(self.store.get('missing'))
        with self.assertRaises(KeyError):
            self.store.transition('missing', 'running')
        for limit in (0, 101, True, 1.5):
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                self.store.recent(limit)
        for number in range(3):
            self.store.create(str(number), 'import', {})
        self.assertEqual([task['task_id'] for task in self.store.recent(2)], ['2', '1'])

    def test_core_database_tables_are_preserved(self):
        init_db(self.path)
        with connect(self.path) as connection:
            connection.execute('CREATE TABLE existing_data (value TEXT)')
            connection.execute("INSERT INTO existing_data VALUES ('keep')")
        TaskStore(self.path)
        with connect(self.path) as connection:
            self.assertEqual(connection.execute('SELECT value FROM existing_data').fetchone()[0], 'keep')
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM books').fetchone()[0], 0)

    def test_invalid_result_does_not_partially_finish_task(self):
        self.store.create('task', 'video', {})
        self.store.transition('task', 'running')
        with self.assertRaises(TypeError):
            self.store.transition('task', 'succeeded', result={'invalid': object()})
        self.assertEqual(self.store.get('task')['state'], 'running')
        self.store.transition('task', 'failed', error='x' * 3000)
        self.assertEqual(len(self.store.get('task')['error']), 2000)


if __name__ == '__main__':
    unittest.main()