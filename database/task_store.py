"""Durable task records shared by the API and the local executor."""
import json
from pathlib import Path
import sqlite3

from .db import connect, now


class TaskConflict(ValueError):
    pass


class TaskStore:
    """Keep task writes separate from long-running novel indexing transactions."""
    TRANSITIONS = {
        'running': ('queued',),
        'succeeded': ('running',),
        'failed': ('queued', 'running'),
        'interrupted': ('queued', 'running'),
    }

    def __init__(self, path):
        self.path = Path(path).resolve()
        with connect(self.path) as connection:
            connection.executescript('''
                CREATE TABLE IF NOT EXISTS background_tasks (
                    task_id TEXT PRIMARY KEY,
                    kind TEXT NOT NULL,
                    input_json TEXT NOT NULL,
                    state TEXT NOT NULL CHECK (
                        state IN ('queued', 'running', 'succeeded', 'failed', 'interrupted')
                    ),
                    progress INTEGER NOT NULL DEFAULT 0 CHECK (progress BETWEEN 0 AND 100),
                    message TEXT NOT NULL,
                    result_json TEXT,
                    error TEXT,
                    resource_key TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    started_at TEXT,
                    finished_at TEXT
                );
                CREATE UNIQUE INDEX IF NOT EXISTS active_task_resource
                    ON background_tasks(resource_key)
                    WHERE resource_key IS NOT NULL AND state IN ('queued', 'running');
                CREATE INDEX IF NOT EXISTS tasks_created_at
                    ON background_tasks(created_at DESC, task_id);
            ''')

    @staticmethod
    def _decode(row):
        if row is None:
            return None
        task = dict(row)
        task['input'] = json.loads(task.pop('input_json'))
        result = task.pop('result_json')
        task['result'] = json.loads(result) if result is not None else None
        return task

    def create(self, task_id, kind, inputs, resource_key=None):
        """Persist queued work and reserve its resource until the task becomes terminal."""
        payload = json.dumps(inputs, ensure_ascii=False)
        timestamp = now()
        try:
            with connect(self.path) as connection:
                connection.execute('''
                    INSERT INTO background_tasks
                        (task_id, kind, input_json, state, message, resource_key, created_at, updated_at)
                    VALUES (?, ?, ?, 'queued', 'Queued', ?, ?, ?)
                ''', (task_id, kind, payload, resource_key, timestamp, timestamp))
        except sqlite3.IntegrityError as error:
            raise TaskConflict('Task ID or active resource is already registered') from error
        return self.get(task_id)

    def get(self, task_id):
        with connect(self.path) as connection:
            return self._decode(connection.execute(
                'SELECT * FROM background_tasks WHERE task_id=?', (task_id,),
            ).fetchone())

    def recent(self, limit=20):
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
            raise ValueError('Task history limit must be between 1 and 100')
        with connect(self.path) as connection:
            return [self._decode(row) for row in connection.execute(
                'SELECT * FROM background_tasks ORDER BY created_at DESC, task_id LIMIT ?', (limit,),
            )]

    def transition(self, task_id, state, *, result=None, error=None, message=None):
        """Validate and update state atomically; terminal records cannot be restarted."""
        if state not in self.TRANSITIONS:
            raise ValueError(f'Unsupported task transition: {state}')
        result_json = json.dumps(result, ensure_ascii=False) if state == 'succeeded' else None
        timestamp = now()
        with connect(self.path) as connection:
            # 状态检查和写入必须在同一写事务内，避免两个执行者同时接管任务。
            connection.execute('BEGIN IMMEDIATE')
            row = connection.execute(
                'SELECT state FROM background_tasks WHERE task_id=?', (task_id,),
            ).fetchone()
            if row is None:
                raise KeyError(task_id)
            if row['state'] not in self.TRANSITIONS[state]:
                raise ValueError(f"Cannot transition {row['state']} to {state}")
            connection.execute('''
                UPDATE background_tasks SET state=?, result_json=?, error=?, message=?, updated_at=?,
                    progress=CASE WHEN ?='succeeded' THEN 100 ELSE progress END,
                    started_at=CASE WHEN ?='running' THEN ? ELSE started_at END,
                    finished_at=CASE WHEN ?='running' THEN NULL ELSE ? END
                WHERE task_id=?
            ''', (state, result_json, str(error)[:2000] if error is not None else None,
                  message or state.capitalize(), timestamp, state, state, timestamp,
                  state, timestamp, task_id))
        return self.get(task_id)

    def progress(self, task_id, value, message):
        """Keep running progress monotonic and ignore callbacks after completion."""
        value = max(0, min(100, int(value)))
        with connect(self.path) as connection:
            changed = connection.execute('''
                UPDATE background_tasks SET progress=MAX(progress, ?), message=?, updated_at=?
                WHERE task_id=? AND state='running'
            ''', (value, str(message)[:2000], now(), task_id)).rowcount
        return bool(changed)

    def interrupt_unfinished(self, reason):
        """Mark abandoned records, without replaying work, under exclusive execution ownership."""
        timestamp = now()
        with connect(self.path) as connection:
            return connection.execute('''
                UPDATE background_tasks SET state='interrupted', error=?, message=?,
                    updated_at=?, finished_at=?
                WHERE state IN ('queued', 'running')
            ''', (str(reason)[:2000], 'Interrupted', timestamp, timestamp)).rowcount

    def delete_terminal(self, task_id):
        """Delete one finished task record; active tasks must finish before removal."""
        with connect(self.path) as connection:
            connection.execute('BEGIN IMMEDIATE')
            row = connection.execute(
                'SELECT state FROM background_tasks WHERE task_id=?', (task_id,),
            ).fetchone()
            if row is None:
                return False
            if row['state'] in ('queued', 'running'):
                raise TaskConflict('Cannot delete an active task; wait for it to finish or stop the service')
            connection.execute('DELETE FROM background_tasks WHERE task_id=?', (task_id,))
        return True

    def prune_terminal(self, keep):
        """Keep the newest ``keep`` finished records and delete older ones; active tasks stay."""
        if isinstance(keep, bool) or not isinstance(keep, int) or keep < 0:
            raise ValueError('Task history limit must be a non-negative integer')
        if keep == 0:
            return 0
        with connect(self.path) as connection:
            connection.execute('BEGIN IMMEDIATE')
            rows = connection.execute('''
                SELECT task_id FROM background_tasks
                WHERE state NOT IN ('queued', 'running')
                ORDER BY created_at DESC, task_id DESC
            ''').fetchall()
            stale = [row['task_id'] for row in rows[keep:]]
            if stale:
                connection.executemany(
                    'DELETE FROM background_tasks WHERE task_id=?', [(task_id,) for task_id in stale],
                )
        return len(stale)

    def counts(self):
        """Count records per task state, always including zero-valued states."""
        states = ('queued', 'running', 'succeeded', 'failed', 'interrupted')
        result = {state: 0 for state in states}
        with connect(self.path) as connection:
            for row in connection.execute(
                'SELECT state, COUNT(*) AS total FROM background_tasks GROUP BY state',
            ):
                result[row['state']] = row['total']
        result['total'] = sum(result[state] for state in states)
        return result