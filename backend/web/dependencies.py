"""Shared API helpers for task submission and legacy status mapping."""
from __future__ import annotations

from fastapi.responses import JSONResponse

from backend.task_service import TaskQueueFull, TaskServiceUnavailable
from database.task_store import TaskConflict


def public_task(task):
    return {**task, 'status': {'succeeded': 'done', 'failed': 'error', 'interrupted': 'error'}.get(
        task['state'], task['state'],
    )}


def submit_task(request, kind, inputs, resource_key=None):
    try:
        task_id = request.app.state.task_service.submit(kind, inputs, resource_key=resource_key)
    except (TaskQueueFull, TaskConflict, TaskServiceUnavailable) as error:
        status = 429 if isinstance(error, TaskQueueFull) else 409 if isinstance(error, TaskConflict) else 503
        headers = {'Retry-After': '1'} if status == 429 else None
        return JSONResponse(status_code=status, content={'error': str(error)}, headers=headers)
    return {'task_id': task_id}
