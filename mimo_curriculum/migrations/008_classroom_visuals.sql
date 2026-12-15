-- Classroom Visuals & 3D Scene Cache (v8)

CREATE TABLE IF NOT EXISTS classroom_visuals_cache (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cache_key TEXT NOT NULL UNIQUE,
    canonical_chapter_id INTEGER REFERENCES canonical_chapters(id) ON DELETE CASCADE,
    subject TEXT NOT NULL DEFAULT '',
    topic TEXT NOT NULL DEFAULT '',
    language TEXT NOT NULL DEFAULT 'English',
    payload_json TEXT NOT NULL,
    model_used TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_visuals_cache_key ON classroom_visuals_cache(cache_key);
