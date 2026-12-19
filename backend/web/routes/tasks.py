from __future__ import annotations

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse

from database.task_store import TaskConflict

from ..dependencies import public_task

router = APIRouter()


@router.get('/api/task/{task_id}')
def task_status(task_id: str, request: Request):
    task = request.app.state.task_store.get(task_id)
    if task is None:
        return JSONResponse(status_code=404, content={'error': 'task not found'})
    return public_task(task)


@router.get('/api/tasks/summary')
def task_summary(request: Request):
    return request.app.state.task_service.summary()


@router.get('/api/tasks')
def task_history(request: Request, limit: int = Query(20, ge=1, le=100)):
    return [public_task(task) for task in request.app.state.task_store.recent(limit)]


@router.post('/api/task/{task_id}/cancel')
def cancel_task(task_id: str, request: Request):
    try:
        cancelled = request.app.state.task_service.cancel(task_id)
    except TaskConflict as error:
        return JSONResponse(status_code=409, content={'error': str(error)})
    if not cancelled:
        return JSONResponse(status_code=404, content={'error': 'task not found'})
    return {'cancelled': True, 'task_id': task_id}


@router.delete('/api/task/{task_id}')
def delete_task(task_id: str, request: Request):
    try:
        deleted = request.app.state.task_service.delete(task_id)
    except TaskConflict as error:
        return JSONResponse(status_code=409, content={'error': str(error)})
    if not deleted:
        return JSONResponse(status_code=404, content={'error': 'task not found'})
    return {'deleted': True, 'task_id': task_id}
