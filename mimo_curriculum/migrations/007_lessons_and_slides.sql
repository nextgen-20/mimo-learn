-- Mimo Interactive Classroom: Topics -> Lessons -> Ordered Slides & Narration State (v7)

CREATE TABLE IF NOT EXISTS chapter_lessons (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    canonical_chapter_id INTEGER NOT NULL REFERENCES canonical_chapters(id) ON DELETE CASCADE,
    lesson_order INTEGER NOT NULL DEFAULT 0,
    title TEXT NOT NULL,
    topics_json TEXT NOT NULL DEFAULT '[]',
    objectives_json TEXT NOT NULL DEFAULT '[]',
    estimated_minutes INTEGER NOT NULL DEFAULT 10,
    concepts_json TEXT NOT NULL DEFAULT '[]',
    recap_summary TEXT NOT NULL DEFAULT '',
    language TEXT NOT NULL DEFAULT 'English',
    source_origin TEXT NOT NULL DEFAULT 'ai_independent' CHECK (
        source_origin IN ('source_derived', 'ai_independent')
    ),
    source_reference TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (canonical_chapter_id, lesson_order, language)
);

CREATE TABLE IF NOT EXISTS lesson_slides (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lesson_id INTEGER NOT NULL REFERENCES chapter_lessons(id) ON DELETE CASCADE,
    slide_order INTEGER NOT NULL,
    slide_type TEXT NOT NULL CHECK (
        slide_type IN (
            'introduction',
            'concept_explanation',
            'definition',
            'diagram',
            'comparison',
            'step_by_step',
            'worked_example',
            'real_world_application',
            'mcq',
            'true_false',
            'short_answer',
            'knowledge_check',
            'recap'
        )
    ),
    title TEXT NOT NULL,
    content_json TEXT NOT NULL DEFAULT '{}',
    narration_text TEXT NOT NULL DEFAULT '',
    diagram_spec TEXT NOT NULL DEFAULT '',
    question_json TEXT NOT NULL DEFAULT '{}',
    hint_1 TEXT NOT NULL DEFAULT '',
    hint_2 TEXT NOT NULL DEFAULT '',
    simpler_explanation TEXT NOT NULL DEFAULT '',
    source_origin TEXT NOT NULL DEFAULT 'ai_independent' CHECK (
        source_origin IN ('source_derived', 'ai_independent')
    ),
    UNIQUE (lesson_id, slide_order)
);

CREATE TABLE IF NOT EXISTS slide_attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES lesson_sessions(id) ON DELETE CASCADE,
    slide_id INTEGER NOT NULL REFERENCES lesson_slides(id) ON DELETE CASCADE,
    student_answer TEXT NOT NULL,
    is_correct INTEGER NOT NULL,
    feedback TEXT NOT NULL DEFAULT '',
    hints_used INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

ALTER TABLE lesson_sessions ADD COLUMN current_lesson_id INTEGER;
ALTER TABLE lesson_sessions ADD COLUMN current_slide_index INTEGER NOT NULL DEFAULT 0;
ALTER TABLE lesson_sessions ADD COLUMN completed_slides_json TEXT NOT NULL DEFAULT '[]';
ALTER TABLE lesson_sessions ADD COLUMN narration_enabled INTEGER NOT NULL DEFAULT 1;
ALTER TABLE lesson_sessions ADD COLUMN last_active_at TEXT;

CREATE INDEX IF NOT EXISTS idx_lessons_chap ON chapter_lessons(canonical_chapter_id, lesson_order);
CREATE INDEX IF NOT EXISTS idx_slides_lesson ON lesson_slides(lesson_id, slide_order);
CREATE INDEX IF NOT EXISTS idx_slide_attempts_sess ON slide_attempts(session_id, slide_id);
