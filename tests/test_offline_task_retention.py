from pathlib import Path
import tempfile
import unittest

from backend.task_service import TaskService, task_options
from database.db import connect
from database.task_store import TaskConflict, TaskStore
from task_helpers import ManualExecutor


def finish(store, task_id, state='succeeded'):
    store.create(task_id, 'import', {'path': 'x'})
    if state == 'interrupted':
        store.transition(task_id, 'interrupted', error='stopped')
        return
    store.transition(task_id, 'running')
    store.transition(task_id, state,
                     result={'ok': True} if state == 'succeeded' else None,
                     error='failed' if state == 'failed' else None)


class StoreDeletionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.store = TaskStore(Path(temporary.name) / 'tasks.db')

    def test_delete_terminal_task_removes_only_that_record(self):
        finish(self.store, 'a')
        finish(self.store, 'b', 'failed')
        self.assertTrue(self.store.delete_terminal('a'))
        self.assertIsNone(self.store.get('a'))
        self.assertIsNotNone(self.store.get('b'))
        self.assertFalse(self.store.delete_terminal('a'))

    def test_delete_active_task_is_rejected(self):
        self.store.create('queued', 'import', {})
        with self.assertRaises(TaskConflict):
            self.store.delete_terminal('queued')
        self.store.transition('queued', 'running')
        with self.assertRaises(TaskConflict):
            self.store.delete_terminal('queued')
        self.assertIsNotNone(self.store.get('queued'))

    def test_prune_keeps_newest_terminal_records_and_active_tasks(self):
        for index in range(5):
            finish(self.store, f'done{index}')
        self.store.create('active', 'import', {})
        with connect(self.store.path) as connection:
            for index in range(5):
                connection.execute(
                    'UPDATE background_tasks SET created_at=? WHERE task_id=?',
                    (f'2026-01-01T00:00:0{index}+00:00', f'done{index}'),
                )
            connection.execute(
                'UPDATE background_tasks SET created_at=? WHERE task_id=?',
                ('2025-01-01T00:00:00+00:00', 'active'),
            )
        self.assertEqual(self.store.prune_terminal(2), 3)
        remaining = {task['task_id'] for task in self.store.recent(10)}
        self.assertEqual(remaining, {'done3', 'done4', 'active'})

    def test_prune_zero_disables_cleanup_and_rejects_invalid_limits(self):
        finish(self.store, 'a')
        finish(self.store, 'b')
        self.assertEqual(self.store.prune_terminal(0), 0)
        self.assertEqual(len(self.store.recent(10)), 2)
        for invalid in (-1, True, '2'):
            with self.subTest(limit=invalid):
                with self.assertRaises(ValueError):
                    self.store.prune_terminal(invalid)


class ServiceRetentionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.store = TaskStore(Path(temporary.name) / 'tasks.db')
        for index in range(5):
            finish(self.store, f'done{index}')
        with connect(self.store.path) as connection:
            for index in range(5):
                connection.execute(
                    'UPDATE background_tasks SET created_at=? WHERE task_id=?',
                    (f'2026-01-01T00:00:0{index}+00:00', f'done{index}'),
                )

    def test_start_prunes_old_terminal_records(self):
        executor = ManualExecutor()
        service = TaskService(self.store, {}, history_limit=2,
                              executor_factory=lambda **options: executor)
        service.start()
        try:
            remaining = {task['task_id'] for task in self.store.recent(10)}
            self.assertEqual(remaining, {'done3', 'done4'})
        finally:
            service.shutdown()

    def test_zero_history_limit_keeps_all_terminal_records(self):
        executor = ManualExecutor()
        service = TaskService(self.store, {}, history_limit=0,
                              executor_factory=lambda **options: executor)
        service.start()
        try:
            self.assertEqual(len(self.store.recent(10)), 5)
        finally:
            service.shutdown()

    def test_invalid_history_limit_is_rejected(self):
        for invalid in (-1, True, 100001):
            with self.subTest(limit=invalid):
                with self.assertRaises(ValueError):
                    TaskService(self.store, {}, history_limit=invalid)

    def test_task_options_reads_history_limit(self):
        self.assertEqual(task_options({'tasks': {'history_limit': 10}}),
                         {'max_workers': 1, 'max_queued': 16, 'history_limit': 10})
        self.assertEqual(task_options({})['history_limit'], 500)
        with self.assertRaises(ValueError):
            task_options({'tasks': {'history_limit_typo': 1}})

    def test_service_delete_delegates_and_keeps_active_tasks(self):
        service = TaskService(self.store, {})
        self.assertTrue(service.delete('done0'))
        self.assertIsNone(self.store.get('done0'))
        service.store.create('active', 'import', {})
        with self.assertRaises(TaskConflict):
            service.delete('active')


if __name__ == '__main__':
    unittest.main()
