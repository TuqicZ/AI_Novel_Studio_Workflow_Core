"""Persistence helpers extracted from WorkflowImporter.

These functions own the SQLite writes and pure helpers used while a novel is
imported, so the importer can focus on orchestration and progress reporting.
"""
from __future__ import annotations

import json
from pathlib import Path

from database.db import connect, init_db, now
from .analyzer import LocalAnalyzer

CHAPTER_TABLES = {'chapters', 'characters', 'events', 'foreshadows'}


def ensure_database(root) -> Path:
    """Create the studio database and its schema inside ``root``."""
    database = Path(root) / 'database' / 'studio.db'
    init_db(database)
    return database


def database_path(root) -> Path:
    return Path(root) / 'database' / 'studio.db'


def unique_chapter_number(seen: set, sequence: int, raw) -> int:
    """Reuse a positive, unseen chapter number; otherwise pick the next free one."""
    number = raw
    if number in seen or number < 1:
        while sequence in seen:
            sequence += 1
        number = sequence
    seen.add(number)
    return number


def create_book(connection, *, name, author, source_path, chapter_count, timestamp):
    """Insert a new book row and return its id."""
    cursor = connection.execute(
        'INSERT INTO books(name,author,source_path,chapter_count,status,created_at,updated_at)'
        ' VALUES(?,?,?,?,?,?,?)',
        (name, author, str(source_path), chapter_count, 'processing', timestamp, timestamp),
    )
    connection.commit()
    return cursor.lastrowid


def store_chapter(connection, analyzer: LocalAnalyzer, book_id: int, chapter,
                  summary: str, timestamp) -> None:
    """Persist one chapter together with its characters, events and foreshadows."""
    connection.execute(
        'INSERT INTO chapters(book_id,chapter_no,title,content,summary,importance,created_at)'
        ' VALUES(?,?,?,?,?,?,?)',
        (book_id, chapter.number, chapter.title, chapter.content, summary,
         min(1.0, len(chapter.content) / 2000), timestamp),
    )
    for person in analyzer.characters(chapter):
        existing = connection.execute(
            'SELECT id,mentions FROM characters WHERE book_id=? AND name=?',
            (book_id, person['name']),
        ).fetchone()
        if existing:
            connection.execute(
                'UPDATE characters SET mentions=?,last_chapter=?,updated_at=? WHERE id=?',
                (existing['mentions'] + person['mentions'], chapter.number, timestamp, existing['id']),
            )
        else:
            connection.execute(
                'INSERT INTO characters(book_id,name,description,first_chapter,last_chapter,'
                'mentions,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)',
                (book_id, person['name'], '待AI补充', chapter.number, chapter.number,
                 person['mentions'], timestamp, timestamp),
            )
    for event in analyzer.events(chapter):
        connection.execute(
            'INSERT INTO events(book_id,chapter_no,title,description,importance,created_at)'
            ' VALUES(?,?,?,?,?,?)',
            (book_id, chapter.number, event['title'], event['description'], event['importance'], timestamp),
        )
    for foreshadow in analyzer.foreshadows(chapter):
        connection.execute(
            'INSERT INTO foreshadows(book_id,chapter_no,clue,payoff_hint,status,created_at)'
            ' VALUES(?,?,?,?,?,?)',
            (book_id, chapter.number, foreshadow['clue'], foreshadow['payoff_hint'],
             foreshadow['status'], timestamp),
        )


def mark_indexed(connection, book_id: int) -> None:
    connection.execute(
        'UPDATE books SET status=?,updated_at=? WHERE id=?', ('indexed', now(), book_id),
    )


def count_rows(root, table: str, book_id: int) -> int:
    if table not in CHAPTER_TABLES:
        raise ValueError(f'Unknown chapter table: {table!r}')
    with connect(database_path(root)) as connection:
        return connection.execute(
            f'SELECT COUNT(*) FROM {table} WHERE book_id=?', (book_id,),
        ).fetchone()[0]


def collect_bible(connection, book_id: int, name: str, author: str, encoding: str) -> dict:
    """Assemble the Story Bible payload from stored chapters and analysis rows."""
    chapters = [dict(row) for row in connection.execute(
        'SELECT chapter_no,title,summary FROM chapters WHERE book_id=? ORDER BY chapter_no',
        (book_id,))]
    characters = [dict(row) for row in connection.execute(
        'SELECT name,description,first_chapter,last_chapter,mentions FROM characters '
        'WHERE book_id=? ORDER BY mentions DESC', (book_id,))]
    events = [dict(row) for row in connection.execute(
        'SELECT chapter_no,title,description,importance FROM events WHERE book_id=? ORDER BY chapter_no',
        (book_id,))]
    foreshadows = [dict(row) for row in connection.execute(
        'SELECT chapter_no,clue,payoff_hint,status FROM foreshadows WHERE book_id=?', (book_id,))]
    return {
        'book': {'id': book_id, 'name': name, 'author': author, 'source_encoding': encoding},
        'characters': characters,
        'timeline': events,
        'foreshadows': foreshadows,
        'chapter_summaries': chapters,
        'generated_by': 'local-rule-engine',
        'version': 1,
    }


def save_bible(connection, book_id: int, bible: dict) -> None:
    connection.execute(
        'INSERT INTO story_bibles(book_id,content,version,created_at) VALUES(?,?,?,?)',
        (book_id, json.dumps(bible, ensure_ascii=False, indent=2), 1, now()),
    )


def chapter_rows(root, book_id: int) -> list:
    with connect(database_path(root)) as connection:
        return [dict(row) for row in connection.execute(
            'SELECT chapter_no,title,summary FROM chapters WHERE book_id=? ORDER BY chapter_no',
            (book_id,))]


def character_names(root, book_id: int) -> list:
    with connect(database_path(root)) as connection:
        return [row['name'] for row in connection.execute(
            'SELECT name FROM characters WHERE book_id=? ORDER BY mentions DESC', (book_id,))]
