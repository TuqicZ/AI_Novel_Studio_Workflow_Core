from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Form, Request
from fastapi.responses import JSONResponse

from ..dependencies import submit_task

router = APIRouter()


@router.post('/api/video')
async def make_video(request: Request, episode: str = Form('')):
    if not episode:
        return JSONResponse(status_code=400, content={'error': '未指定分集'})
    episode_path = request.app.state.root / 'episodes' / Path(episode).name
    if not episode_path.is_file():
        return JSONResponse(status_code=404, content={'error': '分集不存在'})
    return submit_task(request, 'video', {'path': str(episode_path)},
                       resource_key=f'video:{episode_path.resolve()}')
