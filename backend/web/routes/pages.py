from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse, JSONResponse

STATIC_DIR = (Path(__file__).resolve().parents[1] / 'static').resolve()
router = APIRouter()


@router.get('/', response_class=FileResponse)
def index():
    return FileResponse(STATIC_DIR / 'index.html')


@router.get('/static/{filename}')
def static_asset(filename: str):
    target = (STATIC_DIR / filename).resolve()
    if not target.is_relative_to(STATIC_DIR) or not target.is_file():
        return JSONResponse(status_code=404, content={'error': 'static asset not found'})
    return FileResponse(target)
