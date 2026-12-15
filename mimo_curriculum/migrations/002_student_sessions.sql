-- Mimo Student Profile, Lesson Sessions, Chat & Saved Questions (v2)

CREATE TABLE IF NOT EXISTS student_profiles (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    name TEXT NOT NULL DEFAULT 'Learner',
    grade TEXT NOT NULL DEFAULT 'Grade 5',
    daily_goal_minutes INTEGER NOT NULL DEFAULT 20,
    voice_enabled INTEGER NOT NULL DEFAULT 1,
    voice_speed REAL NOT NULL DEFAULT 1.0,
    theme TEXT NOT NULL DEFAULT 'lavender',
    notifications_enabled INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

INSERT OR IGNORE INTO student_profiles (id, name, grade) VALUES (1, 'Learner', 'Grade 5');

CREATE TABLE IF NOT EXISTS lesson_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    canonical_chapter_id INTEGER NOT NULL REFERENCES canonical_chapters(id) ON DELETE CASCADE,
    grade TEXT NOT NULL,
    subject TEXT NOT NULL,
    book TEXT NOT NULL,
    chapter TEXT NOT NULL,
    chapter_number TEXT NOT NULL DEFAULT '',
    mode TEXT NOT NULL DEFAULT 'lesson' CHECK (mode IN ('lesson', 'revision')),
    status TEXT NOT NULL DEFAULT 'in_progress' CHECK (status IN ('in_progress', 'paused', 'completed')),
    current_step_index INTEGER NOT NULL DEFAULT 0,
    total_steps INTEGER NOT NULL DEFAULT 1,
    progress_percent INTEGER NOT NULL DEFAULT 0,
    started_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    completed_at TEXT
);

CREATE TABLE IF NOT EXISTS chat_conversations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    grade TEXT,
    subject TEXT,
    chapter TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS chat_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL REFERENCES chat_conversations(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('student', 'mimo')),
    content TEXT NOT NULL,
    attachment_name TEXT,
    attachment_type TEXT,
    sources_json TEXT NOT NULL DEFAULT '[]',
    response_kind TEXT NOT NULL DEFAULT 'curriculum_metadata',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS saved_questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    grade TEXT NOT NULL,
    subject TEXT NOT NULL,
    chapter TEXT NOT NULL,
    question TEXT NOT NULL,
    answer_summary TEXT NOT NULL,
    source_reference TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_sessions_status ON lesson_sessions(status, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_chat_messages_conv ON chat_messages(conversation_id, id ASC);
