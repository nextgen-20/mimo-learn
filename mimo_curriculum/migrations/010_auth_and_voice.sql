-- Multi-Student Authentication, Session Ownership, and Multilingual Voice Cache (v10)

-- 1. Authenticated user accounts (separate from student_profiles.id)
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'student' CHECK (role IN ('student', 'admin')),
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 2. Link student_profiles to users explicitly & store language/voice preferences
ALTER TABLE student_profiles ADD COLUMN user_id INTEGER REFERENCES users(id) ON DELETE CASCADE;
ALTER TABLE student_profiles ADD COLUMN preferred_language TEXT NOT NULL DEFAULT 'English (India)';
ALTER TABLE student_profiles ADD COLUMN preferred_voice_id TEXT NOT NULL DEFAULT '';

-- 3. Server-side opaque auth sessions with expiration and revocation
CREATE TABLE IF NOT EXISTS auth_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    student_id INTEGER NOT NULL REFERENCES student_profiles(id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE,
    expires_at TEXT NOT NULL,
    revoked_at TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_auth_sessions_token ON auth_sessions(token_hash);
CREATE INDEX IF NOT EXISTS idx_student_profiles_user ON student_profiles(user_id);

-- 4. Reusable Master Lesson audio cache (non-PII, keyed by version + language + voice + text_hash)
CREATE TABLE IF NOT EXISTS master_audio_cache (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lesson_version INTEGER NOT NULL DEFAULT 1,
    language TEXT NOT NULL,
    voice_id TEXT NOT NULL DEFAULT '',
    text_hash TEXT NOT NULL,
    provider TEXT NOT NULL,
    audio_base64 TEXT NOT NULL DEFAULT '',
    mime_type TEXT NOT NULL DEFAULT 'audio/mpeg',
    duration_ms INTEGER NOT NULL DEFAULT 0,
    chunks_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (lesson_version, language, voice_id, text_hash)
);

-- 5. Session-isolated personalized audio cache (Ask Mimo / custom explanations)
CREATE TABLE IF NOT EXISTS personalized_audio_cache (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES lesson_sessions(id) ON DELETE CASCADE,
    language TEXT NOT NULL,
    voice_id TEXT NOT NULL DEFAULT '',
    text_hash TEXT NOT NULL,
    provider TEXT NOT NULL,
    audio_base64 TEXT NOT NULL DEFAULT '',
    mime_type TEXT NOT NULL DEFAULT 'audio/mpeg',
    duration_ms INTEGER NOT NULL DEFAULT 0,
    chunks_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (session_id, language, voice_id, text_hash)
);
