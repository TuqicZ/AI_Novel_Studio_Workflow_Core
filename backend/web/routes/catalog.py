from __future__ import annotations

import json

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from database.db import connect

router = APIRouter()


@router.get('/api/health')
def health(request: Request):
    return {'status': 'ok', 'database': str(request.app.state.database_path)}


@router.get('/api/episodes')
def episodes(request: Request):
    directory = request.app.state.root / 'episodes'
    out = []
    for path in sorted(directory.glob('*.json')):
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
            out.append({'name': path.name, 'book_id': data.get('book_id'),
                        'episode': data.get('episode'), 'title': data.get('title', ''),
                        'scenes': len(data.get('scenes', []))})
        except Exception:
            out.append({'name': path.name, 'book_id': None, 'episode': None, 'title': '', 'scenes': 0})
    return out


@router.get('/api/books')
def books(request: Request):
    with connect(request.app.state.database_path) as connection:
        return [dict(row) for row in connection.execute('SELECT * FROM books ORDER BY id DESC').fetchall()]


@router.get('/api/books/{book_id}')
def book(book_id: int, request: Request):
    with connect(request.app.state.database_path) as connection:
        found = connection.execute('SELECT * FROM books WHERE id=?', (book_id,)).fetchone()
        if not found:
            return JSONResponse(status_code=404, content={'error': 'book not found'})
        return {
            'book': dict(found),
            'chapters': [dict(r) for r in connection.execute(
                'SELECT id,chapter_no,title,summary,importance FROM chapters WHERE book_id=?', (book_id,))],
            'characters': [dict(r) for r in connection.execute(
                'SELECT * FROM characters WHERE book_id=?', (book_id,))],
            'events': [dict(r) for r in connection.execute(
                'SELECT * FROM events WHERE book_id=?', (book_id,))],
            'foreshadows': [dict(r) for r in connection.execute(
                'SELECT * FROM foreshadows WHERE book_id=?', (book_id,))],
        }
