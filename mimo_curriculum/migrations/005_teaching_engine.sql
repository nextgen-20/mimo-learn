-- Mimo AI Teaching Engine: chapter concepts, adaptive concept progress, and lesson interactions (v5)

CREATE TABLE IF NOT EXISTS chapter_concepts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    canonical_chapter_id INTEGER NOT NULL REFERENCES canonical_chapters(id) ON DELETE CASCADE,
    concept_order INTEGER NOT NULL,
    title TEXT NOT NULL,
    explanation TEXT NOT NULL,
    everyday_example TEXT NOT NULL DEFAULT '',
    visual_diagram_type TEXT NOT NULL DEFAULT 'diagram',
    visual_diagram_data TEXT NOT NULL DEFAULT '',
    check_question TEXT NOT NULL DEFAULT '',
    expected_answer_points TEXT NOT NULL DEFAULT '',
    hint_1 TEXT NOT NULL DEFAULT '',
    hint_2 TEXT NOT NULL DEFAULT '',
    simpler_explanation TEXT NOT NULL DEFAULT '',
    simpler_example TEXT NOT NULL DEFAULT '',
    source_origin TEXT NOT NULL DEFAULT 'ai_independent' CHECK (
        source_origin IN ('source_derived', 'ai_independent')
    ),
    source_reference TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (canonical_chapter_id, concept_order)
);

CREATE TABLE IF NOT EXISTS concept_progress (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    canonical_chapter_id INTEGER NOT NULL REFERENCES canonical_chapters(id) ON DELETE CASCADE,
    concept_id INTEGER NOT NULL REFERENCES chapter_concepts(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'not_started' CHECK (
        status IN ('not_started', 'introduced', 'needs_revision', 'understood')
    ),
    attempts_count INTEGER NOT NULL DEFAULT 0,
    correct_count INTEGER NOT NULL DEFAULT 0,
    incorrect_count INTEGER NOT NULL DEFAULT 0,
    hints_used INTEGER NOT NULL DEFAULT 0,
    last_student_answer TEXT,
    last_feedback TEXT,
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (canonical_chapter_id, concept_id)
);

CREATE TABLE IF NOT EXISTS lesson_interactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES lesson_sessions(id) ON DELETE CASCADE,
    concept_id INTEGER REFERENCES chapter_concepts(id) ON DELETE SET NULL,
    role TEXT NOT NULL CHECK (role IN ('student', 'mimo')),
    interaction_type TEXT NOT NULL CHECK (
        interaction_type IN ('explain', 'simpler', 'hint', 'question', 'answer', 'evaluation', 'interrupt')
    ),
    content TEXT NOT NULL,
    is_correct INTEGER,
    source_origin TEXT NOT NULL DEFAULT 'ai_independent' CHECK (
        source_origin IN ('source_derived', 'ai_independent', 'system')
    ),
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_concepts_chap ON chapter_concepts(canonical_chapter_id, concept_order);
CREATE INDEX IF NOT EXISTS idx_progress_chap ON concept_progress(canonical_chapter_id, status);
CREATE INDEX IF NOT EXISTS idx_interactions_sess ON lesson_interactions(session_id, id);
