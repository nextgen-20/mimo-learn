-- Mimo 2.0: Chapter-wise Adaptive Visual Teaching Journeys, Student Progress, and Quiz Attempts (v11)

CREATE TABLE IF NOT EXISTS chapter_journeys (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    canonical_chapter_id INTEGER NOT NULL REFERENCES canonical_chapters(id) ON DELETE CASCADE,
    curriculum_version INTEGER NOT NULL DEFAULT 1,
    journey_version INTEGER NOT NULL DEFAULT 1,
    language TEXT NOT NULL DEFAULT 'English',
    status TEXT NOT NULL DEFAULT 'ready' CHECK (status IN ('generating', 'ready', 'failed', 'superseded')),
    is_active INTEGER NOT NULL DEFAULT 1,
    intro_json TEXT NOT NULL DEFAULT '{}',
    topics_json TEXT NOT NULL DEFAULT '[]',
    revision_json TEXT NOT NULL DEFAULT '{}',
    assessment_json TEXT NOT NULL DEFAULT '[]',
    model_used TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (canonical_chapter_id, curriculum_version, journey_version, language)
);

CREATE TABLE IF NOT EXISTS student_chapter_progress (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL DEFAULT 1 REFERENCES student_profiles(id) ON DELETE CASCADE,
    canonical_chapter_id INTEGER NOT NULL REFERENCES canonical_chapters(id) ON DELETE CASCADE,
    journey_id INTEGER REFERENCES chapter_journeys(id) ON DELETE SET NULL,
    current_stage TEXT NOT NULL DEFAULT 'intro' CHECK (
        current_stage IN ('intro', 'topic', 'topic_quiz', 'revision', 'assessment', 'completed')
    ),
    current_topic_index INTEGER NOT NULL DEFAULT 0,
    completed_topics_json TEXT NOT NULL DEFAULT '[]',
    topic_scores_json TEXT NOT NULL DEFAULT '{}',
    weak_topics_json TEXT NOT NULL DEFAULT '[]',
    assessment_score INTEGER,
    assessment_completed INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (student_id, canonical_chapter_id)
);

CREATE TABLE IF NOT EXISTS quiz_attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL DEFAULT 1 REFERENCES student_profiles(id) ON DELETE CASCADE,
    session_id INTEGER REFERENCES lesson_sessions(id) ON DELETE CASCADE,
    canonical_chapter_id INTEGER NOT NULL REFERENCES canonical_chapters(id) ON DELETE CASCADE,
    topic_index INTEGER NOT NULL DEFAULT 0,
    question_type TEXT NOT NULL DEFAULT 'mcq',
    question_hash TEXT NOT NULL DEFAULT '',
    student_answer TEXT NOT NULL DEFAULT '',
    is_correct INTEGER NOT NULL DEFAULT 0,
    difficulty TEXT NOT NULL DEFAULT 'medium',
    feedback TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_chapter_journeys_lookup
    ON chapter_journeys(canonical_chapter_id, curriculum_version, language, is_active, status);
CREATE INDEX IF NOT EXISTS idx_student_chap_prog
    ON student_chapter_progress(student_id, canonical_chapter_id);
CREATE INDEX IF NOT EXISTS idx_quiz_attempts_student
    ON quiz_attempts(student_id, canonical_chapter_id, topic_index);
