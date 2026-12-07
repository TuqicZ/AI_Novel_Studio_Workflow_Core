CREATE TABLE IF NOT EXISTS books (
 id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, author TEXT DEFAULT '', source_path TEXT NOT NULL, chapter_count INTEGER DEFAULT 0, status TEXT DEFAULT 'imported', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chapters (
 id INTEGER PRIMARY KEY AUTOINCREMENT, book_id INTEGER NOT NULL, chapter_no INTEGER NOT NULL, title TEXT NOT NULL, content TEXT NOT NULL, summary TEXT DEFAULT '', importance REAL DEFAULT 0, created_at TEXT NOT NULL, UNIQUE(book_id, chapter_no), FOREIGN KEY(book_id) REFERENCES books(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS characters (
 id INTEGER PRIMARY KEY AUTOINCREMENT, book_id INTEGER NOT NULL, name TEXT NOT NULL, aliases TEXT DEFAULT '[]', description TEXT DEFAULT '', personality TEXT DEFAULT '', first_chapter INTEGER, last_chapter INTEGER, mentions INTEGER DEFAULT 0, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE(book_id, name)
);
CREATE TABLE IF NOT EXISTS events (
 id INTEGER PRIMARY KEY AUTOINCREMENT, book_id INTEGER NOT NULL, chapter_no INTEGER NOT NULL, title TEXT NOT NULL, description TEXT NOT NULL, participants TEXT DEFAULT '[]', importance REAL DEFAULT 0, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS foreshadows (
 id INTEGER PRIMARY KEY AUTOINCREMENT, book_id INTEGER NOT NULL, chapter_no INTEGER NOT NULL, clue TEXT NOT NULL, payoff_hint TEXT DEFAULT '', status TEXT DEFAULT 'open', created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS story_bibles (
 id INTEGER PRIMARY KEY AUTOINCREMENT, book_id INTEGER NOT NULL, content TEXT NOT NULL, version INTEGER DEFAULT 1, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS jobs (
 id TEXT PRIMARY KEY, book_id INTEGER, kind TEXT NOT NULL, status TEXT NOT NULL, progress INTEGER DEFAULT 0, message TEXT DEFAULT '', error TEXT DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chapters_book ON chapters(book_id);
CREATE INDEX IF NOT EXISTS idx_events_book ON events(book_id);
