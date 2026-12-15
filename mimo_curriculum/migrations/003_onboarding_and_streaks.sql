-- Onboarding completion flag and real daily streak tracking (v3)

ALTER TABLE student_profiles ADD COLUMN onboarding_completed INTEGER NOT NULL DEFAULT 0;
ALTER TABLE student_profiles ADD COLUMN current_streak INTEGER NOT NULL DEFAULT 0;
ALTER TABLE student_profiles ADD COLUMN best_streak INTEGER NOT NULL DEFAULT 0;
ALTER TABLE student_profiles ADD COLUMN last_streak_date TEXT;

CREATE TABLE IF NOT EXISTS streak_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_date TEXT NOT NULL UNIQUE,
    event_type TEXT NOT NULL CHECK (event_type IN ('completed_lesson', 'knowledge_check')),
    reference_id INTEGER,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
