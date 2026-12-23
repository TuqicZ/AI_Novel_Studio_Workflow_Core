"""Bounded local execution with durable task records and exclusive ownership."""
from concurrent.futures import ThreadPoolExecutor
import logging
import threading
import uuid

from filelock import FileLock, Timeout

from database.task_store import TaskConflict


class TaskQueueFull(RuntimeError):
    pass


class TaskServiceUnavailable(RuntimeError):
    pass


def task_options(settings):
    """Read task settings without silently accepting misspelled capacity keys."""
    options = settings.get('tasks', {})
    if not isinstance(options, dict):
        raise ValueError('tasks must be a JSON object')
    unknown = set(options) - {'max_workers', 'max_queued', 'history_limit'}
    if unknown:
        raise ValueError(f'Unknown task settings: {sorted(unknown)}')
    return {'max_workers': options.get('max_workers', 1),
            'max_queued': options.get('max_queued', 16),
            'history_limit': options.get('history_limit', 500)}


class TaskService:
    """Bound admitted work to workers plus queue slots, with one owner per task database."""
    def __init__(self, store, handlers, *, max_workers=1, max_queued=16,
                 history_limit=500, executor_factory=ThreadPoolExecutor):
        for name, value, minimum, maximum in (
            ('max_workers', max_workers, 1, 8), ('max_queued', max_queued, 0, 128),
            ('history_limit', history_limit, 0, 100000),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
                raise ValueError(f'{name} must be an integer between {minimum} and {maximum}')
        self.store = store
        self.handlers = dict(handlers)
        self.max_workers = max_workers
        self.max_queued = max_queued
        self.history_limit = history_limit
        self._executor_factory = executor_factory
        self._executor = None
        self._accepting = False
        self._mutex = threading.Lock()
        self._capacity = threading.BoundedSemaphore(max_workers + max_queued)
        self._futures = {}
        self._ownership = FileLock(str(store.path) + '.lock', thread_local=False)
        self.log = logging.getLogger('tasks')

    def start(self):
        """Acquire ownership before recovery so another live executor is never interrupted."""
        with self._mutex:
            if self._executor is not None:
                raise TaskServiceUnavailable('Task service is already started or stopping')
            try:
                self._ownership.acquire(timeout=0)
            except Timeout as error:
                raise TaskServiceUnavailable(
                    'Another task executor owns this database; run one web worker per project',
                ) from error
            try:
                # 仅在独占执行锁到手后对账，不能中断另一仍存活进程的任务。
                self.store.interrupt_unfinished('Previous process stopped before task completion')
                if self.history_limit:
                    self.store.prune_terminal(self.history_limit)
                self._executor = self._executor_factory(
                    max_workers=self.max_workers, thread_name_prefix='novel-task',
                )
                self._accepting = True
            except BaseException:
                self._ownership.release()
                raise

    def submit(self, kind, inputs, *, resource_key=None):
        """Persist before scheduling; the returned ID confirms admission, not completion."""
        with self._mutex:
            if not self._accepting:
                raise TaskServiceUnavailable('Task service is not accepting work')
            if kind not in self.handlers:
                raise ValueError(f'Unknown task kind: {kind}')
            if not self._capacity.acquire(blocking=False):
                raise TaskQueueFull('Task queue is full; retry after an existing task finishes')
            task_id = uuid.uuid4().hex
            try:
                self.store.create(task_id, kind, inputs, resource_key=resource_key)
            except BaseException:
                self._capacity.release()
                raise
            try:
                future = self._executor.submit(self._execute, task_id)
            except BaseException as error:
                try:
                    self.store.transition(task_id, 'failed', error=error, message='Submission failed')
                finally:
                    self._capacity.release()
                raise TaskServiceUnavailable('Task executor rejected submission') from error
            self._futures[task_id] = future
        future.add_done_callback(lambda completed: self._completed(task_id, completed))
        return task_id

    def delete(self, task_id):
        """Remove one finished task record; the store rejects queued or running tasks."""
        return self.store.delete_terminal(task_id)

    def summary(self):
        """Expose task state counts and configured capacity for operational checks."""
        return {
            'states': self.store.counts(),
            'capacity': {
                'max_workers': self.max_workers,
                'max_queued': self.max_queued,
                'history_limit': self.history_limit,
            },
        }

    def cancel(self, task_id):
        """Cancel a queued task before a worker starts it; returns False when missing."""
        with self._mutex:
            task = self.store.get(task_id)
            if task is None:
                return False
            if task['state'] != 'queued':
                raise TaskConflict('Only queued tasks can be cancelled')
            future = self._futures.get(task_id)
        try:
            self.store.transition(task_id, 'interrupted', error='Cancelled before start', message='Cancelled')
        except ValueError as error:
            raise TaskConflict('Only queued tasks can be cancelled') from error
        if future is not None:
            future.cancel()
        return True

    def _execute(self, task_id):
        try:
            current = self.store.get(task_id)
            if current is None or current['state'] != 'queued':
                return
            try:
                task = self.store.transition(task_id, 'running', message='Running')
            except ValueError:
                # 取消可能发生在读取状态与迁移之间；已终态的任务不应再次执行。
                return
            result = self.handlers[task['kind']](
                task['input'], lambda value, message: self.store.progress(task_id, value, message),
            )
            self.store.transition(task_id, 'succeeded', result=result, message='Completed')
        except Exception as error:
            self.log.warning('Task %s failed (%s)', task_id, type(error).__name__)
            try:
                self.store.transition(task_id, 'failed', error=error, message='Failed')
            except ValueError:
                self.log.info('Task %s is already terminal; failure was not recorded', task_id)
        except BaseException as error:
            self.store.transition(task_id, 'interrupted', error=type(error).__name__, message='Interrupted')
            raise

    def _completed(self, task_id, future):
        try:
            if future.cancelled():
                try:
                    self.store.transition(task_id, 'interrupted', error='Service stopped before execution')
                except ValueError:
                    pass
        finally:
            with self._mutex:
                self._futures.pop(task_id, None)
            self._capacity.release()

    def shutdown(self):
        """Reject new work, cancel queued futures and drain running handlers before unlocking."""
        with self._mutex:
            self._accepting = False
            executor = self._executor
        if executor is None:
            return
        try:
            # 回调也会获取互斥锁，因此等待线程退出时不能持有该锁。
            executor.shutdown(wait=True, cancel_futures=True)
            self.store.interrupt_unfinished('Service stopped before task completion')
        finally:
            with self._mutex:
                self._executor = None
            self._ownership.release()