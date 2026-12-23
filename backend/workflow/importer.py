from __future__ import annotations

import json
import logging
from pathlib import Path

from ..agents.qwen import QwenAgent
from ..settings import load_settings, validate_settings
from .analyzer import LocalAnalyzer
from .chapter_parser import decode_file, parse_chapters
from .ingest import (
    chapter_rows, character_names, collect_bible, count_rows, create_book,
    database_path, ensure_database, mark_indexed, save_bible, store_chapter,
    unique_chapter_number,
)
from database.db import connect, now


class WorkflowImporter:
    """Orchestrates novel import: decode, split chapters, analyze and persist."""

    def __init__(self, root=None, settings=None):
        self.root = Path(root or Path(__file__).resolve().parents[2])
        self.settings = validate_settings(
            settings if settings is not None else load_settings(self.root),
        )
        self.log = logging.getLogger('workflow')
        self.qwen = QwenAgent(self.settings, self.log)
        ensure_database(self.root)

    def run(self, input_path, book_name=None, author='', episodes=1, progress=None):
        def report(p, msg):
            if progress:
                progress(max(0, min(100, int(p))), msg)

        report(2, '正在读取并解码文件…')
        path = Path(input_path)
        text, enc = decode_file(path, self.settings.get('encoding_candidates', []))
        report(6, '正在解析章节结构…')
        chapters = parse_chapters(text)
        name = book_name or path.stem
        analyzer = LocalAnalyzer()
        total = len(chapters)
        report(8, f'解析完成，共 {total} 章，开始分析…')

        with connect(database_path(self.root)) as connection:
            timestamp = now()
            book_id = create_book(
                connection, name=name, author=author, source_path=path,
                chapter_count=len(chapters), timestamp=timestamp,
            )
            seen = set()
            sequence = 1
            for index, chapter in enumerate(chapters):
                chapter.number = unique_chapter_number(seen, sequence, chapter.number)
                base = 10 + int(82 * index / total) if total else 90
                report(base, f'正在分析第 {index + 1}/{total} 章：{chapter.title or "无标题"}')
                summary = self._summarize(analyzer, chapter, index, total, base, report)
                store_chapter(connection, analyzer, book_id, chapter, summary, timestamp)
                if (index + 1) % 10 == 0:
                    connection.commit()
            mark_indexed(connection, book_id)

        report(94, '正在生成 Story Bible…')
        bible = self.build_bible(book_id, name, author, enc)
        report(97, '正在生成分集 JSON…')
        episode_paths = self.build_episodes(book_id, episodes)
        report(100, '全部完成')
        return {
            'book_id': book_id, 'book_name': name, 'encoding': enc,
            'chapters': len(chapters),
            'characters': self._count('characters', book_id),
            'events': self._count('events', book_id),
            'foreshadows': self._count('foreshadows', book_id),
            'story_bible': str(bible), 'episodes': episode_paths,
        }

    def _summarize(self, analyzer, chapter, index, total, base, report):
        """Use the local rule summary and optionally enhance it through Ollama."""
        max_chars = self.settings['workflow'].get('max_summary_chars', 900)
        summary = analyzer.summary(chapter, max_chars)
        if self.settings.get('ollama', {}).get('enabled', True) and len(chapter.content) > 80:
            report(base, f'正在调用 AI 概括第 {index + 1}/{total} 章…')
            ai = self.qwen.complete_json(
                '请概括以下小说章节，保留人物、冲突、关键线索：' + chapter.content,
                '{"summary":"字符串"}',
            )
            if isinstance(ai, dict) and ai.get('summary'):
                summary = str(ai['summary'])[:max_chars]
        return summary

    def _count(self, table, book_id):
        return count_rows(self.root, table, book_id)

    def build_bible(self, book_id, name, author, enc):
        with connect(database_path(self.root)) as connection:
            bible = collect_bible(connection, book_id, name, author, enc)
            save_bible(connection, book_id, bible)
        out = self.root / 'story_bible' / f'book_{book_id}.json'
        out.parent.mkdir(exist_ok=True)
        out.write_text(json.dumps(bible, ensure_ascii=False, indent=2), encoding='utf-8')
        return out

    def build_episodes(self, book_id, count):
        outdir = self.root / 'episodes'
        outdir.mkdir(exist_ok=True)
        chapters = chapter_rows(self.root, book_id)
        characters = character_names(self.root, book_id)
        size = self.settings['workflow'].get('episode_chapters', 3)
        result = []
        for index in range(count):
            subset = chapters[index * size:(index + 1) * size]
            if not subset:
                break
            episode = {
                'schema_version': 1,
                'episode': index + 1,
                'book_id': book_id,
                'title': subset[0]['title'],
                'duration_seconds': 180,
                'characters': characters[:12],
                'scenes': [
                    {'scene': number + 1, 'chapter_no': entry['chapter_no'],
                     'location': '待导演Agent确定', 'action': entry['summary'],
                     'dialogue': [], 'video_provider': 'comfyui'}
                    for number, entry in enumerate(subset)
                ],
            }
            path = outdir / f'book_{book_id}_EP{index + 1:03d}.json'
            path.write_text(json.dumps(episode, ensure_ascii=False, indent=2), encoding='utf-8')
            result.append(str(path))
        return result