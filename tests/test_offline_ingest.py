from pathlib import Path
import tempfile
import unittest

from backend.workflow.analyzer import LocalAnalyzer
from backend.workflow.chapter_parser import Chapter
from backend.workflow.ingest import (
    collect_bible, count_rows, create_book, database_path, ensure_database,
    mark_indexed, save_bible, store_chapter, unique_chapter_number,
)
from database.db import connect, now


class UniqueChapterNumberTests(unittest.TestCase):
    def test_first_occurrence_is_kept(self):
        seen, sequence = set(), 1
        self.assertEqual(unique_chapter_number(seen, sequence, 3), 3)
        self.assertEqual(unique_chapter_number(seen, sequence, 5), 5)
        self.assertEqual(seen, {3, 5})

    def test_duplicate_and_non_positive_numbers_use_next_free(self):
        seen, sequence = {1, 2}, 1
        self.assertEqual(unique_chapter_number(seen, sequence, 2), 3)
        self.assertEqual(unique_chapter_number(seen, sequence, 0), 4)
        self.assertEqual(unique_chapter_number(seen, sequence, -1), 5)
        self.assertEqual(seen, {1, 2, 3, 4, 5})


class IngestHelpersTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        ensure_database(self.root)
        self.analyzer = LocalAnalyzer()
        self.chapter = Chapter(number=1, title='开始', content='萧炎说道：神秘玉佩发光。')
        self.timestamp = now()

    def test_store_chapter_persists_analysis_rows_and_counts(self):
        with connect(database_path(self.root)) as connection:
            book_id = create_book(
                connection, name='示例', author='作者', source_path='book.txt',
                chapter_count=1, timestamp=self.timestamp,
            )
            store_chapter(connection, self.analyzer, book_id, self.chapter,
                          'summary text', self.timestamp)
            mark_indexed(connection, book_id)
            connection.commit()
        self.assertEqual(count_rows(self.root, 'chapters', book_id), 1)
        self.assertGreaterEqual(count_rows(self.root, 'characters', book_id), 0)
        with connect(database_path(self.root)) as connection:
            row = connection.execute('SELECT status FROM books WHERE id=?', (book_id,)).fetchone()
            self.assertEqual(row['status'], 'indexed')
            summary = connection.execute(
                'SELECT summary,chapter_no FROM chapters WHERE book_id=?', (book_id,),
            ).fetchone()
            self.assertEqual(summary['summary'], 'summary text')
            self.assertEqual(summary['chapter_no'], 1)

    def test_repeated_character_across_chapters_accumulates_mentions(self):
        second = Chapter(number=2, title='后续', content='萧炎说道：又有动静。')
        with connect(database_path(self.root)) as connection:
            book_id = create_book(
                connection, name='示例', author='', source_path='book.txt',
                chapter_count=2, timestamp=self.timestamp,
            )
            store_chapter(connection, self.analyzer, book_id, self.chapter, 'a', self.timestamp)
            store_chapter(connection, self.analyzer, book_id, second, 'b', self.timestamp)
            connection.commit()
            rows = connection.execute(
                'SELECT name,mentions,first_chapter,last_chapter FROM characters WHERE book_id=?',
                (book_id,),
            ).fetchall()
        by_name = {row['name']: row for row in rows}
        self.assertIn('萧炎', by_name)
        self.assertEqual(by_name['萧炎']['first_chapter'], 1)
        self.assertEqual(by_name['萧炎']['last_chapter'], 2)
        self.assertGreaterEqual(by_name['萧炎']['mentions'], 2)

    def test_bible_payload_round_trip_and_save(self):
        with connect(database_path(self.root)) as connection:
            book_id = create_book(
                connection, name='示例', author='作者', source_path='book.txt',
                chapter_count=1, timestamp=self.timestamp,
            )
            store_chapter(connection, self.analyzer, book_id, self.chapter, '摘要', self.timestamp)
            bible = collect_bible(connection, book_id, '示例', '作者', 'utf-8')
            save_bible(connection, book_id, bible)
            connection.commit()
            saved = connection.execute(
                'SELECT content,version FROM story_bibles WHERE book_id=?', (book_id,),
            ).fetchone()
        self.assertEqual(bible['book']['name'], '示例')
        self.assertEqual(bible['book']['source_encoding'], 'utf-8')
        self.assertEqual(len(bible['chapter_summaries']), 1)
        self.assertEqual(saved['version'], 1)
        self.assertIn('示例', saved['content'])

    def test_count_rows_rejects_unknown_table(self):
        with self.assertRaises(ValueError):
            count_rows(self.root, 'books; DROP TABLE books', 1)

    def test_ensure_database_is_idempotent(self):
        first = ensure_database(self.root)
        second = ensure_database(self.root)
        self.assertEqual(first, second)
        self.assertTrue(first.is_file())


if __name__ == '__main__':
    unittest.main()
