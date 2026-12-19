from __future__ import annotations

from pathlib import Path
import uuid

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import JSONResponse

from ..dependencies import submit_task

router = APIRouter()


@router.post('/api/import')
async def import_book(request: Request, file: UploadFile = File(...), book_name: str = Form(''),
                      episodes: int = Form(1)):
    name = Path(file.filename or 'novel.txt').name
    if name in ('', '.', '..'):
        return JSONResponse(status_code=400, content={'error': 'Invalid file name'})
    target = request.app.state.root / 'novels/input' / f'{uuid.uuid4().hex}_{name}'
    try:
        target.write_bytes(await file.read())
        response = submit_task(request, 'import', {
            'path': str(target), 'original_filename': name,
            'book_name': book_name or Path(name).stem, 'episodes': max(1, min(100, episodes)),
        })
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    if isinstance(response, JSONResponse):
        target.unlink(missing_ok=True)
    return response
