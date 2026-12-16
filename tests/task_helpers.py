"""Deterministic executor used by task-service and API tests."""
from concurrent.futures import Future


class ManualExecutor:
    def __init__(self, **options):
        self.options = options
        self.pending = []
        self.closed = False

    def submit(self, function, *arguments, **options):
        if self.closed:
            raise RuntimeError('Executor is closed')
        future = Future()
        self.pending.append((future, function, arguments, options))
        return future

    def run_next(self):
        future, function, arguments, options = self.pending.pop(0)
        if future.set_running_or_notify_cancel():
            try:
                result = function(*arguments, **options)
            except BaseException as error:
                future.set_exception(error)
            else:
                future.set_result(result)
        return future

    def shutdown(self, wait=True, *, cancel_futures=False):
        self.closed = True
        if cancel_futures:
            for future, function, arguments, options in self.pending:
                future.cancel()
            self.pending.clear()
        elif wait:
            while self.pending:
                self.run_next()