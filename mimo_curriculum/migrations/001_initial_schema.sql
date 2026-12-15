-- Mimo Curriculum Knowledge Ingestion Schema (v1)

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_migrations (
    version TEXT PRIMARY KEY,
    applied_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS grades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    sort_order INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS subjects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    grade_id INTEGER NOT NULL REFERENCES grades(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    UNIQUE (grade_id, name)
);

CREATE TABLE IF NOT EXISTS books (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    UNIQUE (subject_id, name)
);

CREATE TABLE IF NOT EXISTS canonical_chapters (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
    chapter_name TEXT NOT NULL,
    chapter_number TEXT NOT NULL DEFAULT '',
    chapter_orders_json TEXT NOT NULL DEFAULT '[]',
    source_row_count INTEGER NOT NULL DEFAULT 0,
    UNIQUE (book_id, chapter_name, chapter_number)
);

CREATE TABLE IF NOT EXISTS chapter_source_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    canonical_chapter_id INTEGER NOT NULL REFERENCES canonical_chapters(id) ON DELETE CASCADE,
    source_row_index INTEGER NOT NULL UNIQUE,
    row_order INTEGER,
    series TEXT,
    kit_name TEXT,
    sku_name TEXT,
    created_at TEXT,
    source_table TEXT NOT NULL DEFAULT 'digital_content_repository'
);

CREATE TABLE IF NOT EXISTS resources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    canonical_chapter_id INTEGER NOT NULL REFERENCES canonical_chapters(id) ON DELETE CASCADE,
    source_record_id INTEGER NOT NULL REFERENCES chapter_source_records(id) ON DELETE CASCADE,
    resource_type TEXT NOT NULL,
    column_name TEXT NOT NULL,
    label TEXT NOT NULL,
    raw_value TEXT,
    classification TEXT NOT NULL,
    platform TEXT NOT NULL DEFAULT 'none',
    url_reuse_status TEXT NOT NULL DEFAULT 'not_applicable',
    url_total_occurrences INTEGER NOT NULL DEFAULT 0,
    processing_status TEXT NOT NULL DEFAULT 'Pending' CHECK (
        processing_status IN (
            'Pending', 'Accessible', 'Processing', 'Processed',
            'Failed', 'Restricted', 'Unsupported', 'Permission required'
        )
    ),
    content_import_authorized INTEGER NOT NULL DEFAULT 0,
    extracted_text TEXT,
    content_hash TEXT,
    error_detail TEXT,
    source_reference TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (source_record_id, column_name)
);

CREATE TABLE IF NOT EXISTS url_content_cache (
    url TEXT PRIMARY KEY,
    platform TEXT NOT NULL,
    http_status INTEGER,
    content_type TEXT,
    byte_length INTEGER,
    extracted_text TEXT,
    content_hash TEXT,
    status TEXT NOT NULL,
    error_detail TEXT,
    fetched_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS extracted_knowledge (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    resource_id INTEGER REFERENCES resources(id) ON DELETE CASCADE,
    canonical_chapter_id INTEGER NOT NULL REFERENCES canonical_chapters(id) ON DELETE CASCADE,
    knowledge_type TEXT NOT NULL CHECK (
        knowledge_type IN (
            'concept', 'subtopic', 'definition', 'explanation',
            'example', 'formula', 'prerequisite', 'misconception', 'practice_question'
        )
    ),
    topic TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    source_excerpt TEXT NOT NULL DEFAULT '',
    source_origin TEXT NOT NULL DEFAULT 'source_derived' CHECK (
        source_origin IN ('source_derived', 'ai_supplementary')
    ),
    page_or_timestamp_ref TEXT,
    source_reference TEXT NOT NULL,
    confidence REAL NOT NULL DEFAULT 1.0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE VIRTUAL TABLE IF NOT EXISTS knowledge_fts USING fts5(
    topic,
    title,
    content,
    source_excerpt,
    content='extracted_knowledge',
    content_rowid='id'
);

CREATE TRIGGER IF NOT EXISTS extracted_knowledge_ai AFTER INSERT ON extracted_knowledge BEGIN
    INSERT INTO knowledge_fts(rowid, topic, title, content, source_excerpt)
    VALUES (new.id, new.topic, new.title, new.content, new.source_excerpt);
END;

CREATE TRIGGER IF NOT EXISTS extracted_knowledge_ad AFTER DELETE ON extracted_knowledge BEGIN
    INSERT INTO knowledge_fts(knowledge_fts, rowid, topic, title, content, source_excerpt)
    VALUES ('delete', old.id, old.topic, old.title, old.content, old.source_excerpt);
END;

CREATE TRIGGER IF NOT EXISTS extracted_knowledge_au AFTER UPDATE ON extracted_knowledge BEGIN
    INSERT INTO knowledge_fts(knowledge_fts, rowid, topic, title, content, source_excerpt)
    VALUES ('delete', old.id, old.topic, old.title, old.content, old.source_excerpt);
    INSERT INTO knowledge_fts(rowid, topic, title, content, source_excerpt)
    VALUES (new.id, new.topic, new.title, new.content, new.source_excerpt);
END;

CREATE TABLE IF NOT EXISTS current_affairs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id INTEGER,
    grade TEXT NOT NULL,
    quarter_key TEXT NOT NULL,
    quarter_label TEXT NOT NULL,
    raw_value TEXT,
    classification TEXT NOT NULL,
    platform TEXT NOT NULL DEFAULT 'none',
    processing_status TEXT NOT NULL DEFAULT 'Pending' CHECK (
        processing_status IN (
            'Pending', 'Accessible', 'Processing', 'Processed',
            'Failed', 'Restricted', 'Unsupported', 'Permission required'
        )
    ),
    source_reference TEXT NOT NULL,
    UNIQUE (grade, quarter_key)
);

CREATE INDEX IF NOT EXISTS idx_resources_status ON resources(processing_status);
CREATE INDEX IF NOT EXISTS idx_resources_cls ON resources(classification);
CREATE INDEX IF NOT EXISTS idx_resources_chap ON resources(canonical_chapter_id);
CREATE INDEX IF NOT EXISTS idx_knowledge_chap ON extracted_knowledge(canonical_chapter_id);
CREATE INDEX IF NOT EXISTS idx_knowledge_type ON extracted_knowledge(knowledge_type);
