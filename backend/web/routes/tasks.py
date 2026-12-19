from __future__ import annotations

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse

from ..dependencies import public_task

router = APIRouter()


@router.get('/api/task/{task_id}')
def task_status(task_id: str, request: Request):
    task = request.app.state.task_store.get(task_id)
    if task is None:
        return JSONResponse(status_code=404, content={'error': 'task not found'})
    return public_task(task)


@router.get('/api/tasks')
def task_history(request: Request, limit: int = Query(20, ge=1, le=100)):
    return [public_task(task) for task in request.app.state.task_store.recent(limit)]
