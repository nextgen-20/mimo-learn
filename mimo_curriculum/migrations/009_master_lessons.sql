-- Master Lessons, Versioned Visual Assets, Multi-Student Isolation, and Lease Concurrency (v9)

-- 1. Curriculum version tracking on canonical_chapters
ALTER TABLE canonical_chapters ADD COLUMN curriculum_version INTEGER NOT NULL DEFAULT 1;

-- 2. Replace single-student CHECK(id = 1) on student_profiles with multi-student support
CREATE TABLE IF NOT EXISTS student_profiles_new (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL DEFAULT 'Learner',
    grade TEXT NOT NULL DEFAULT 'Grade 5',
    daily_goal_minutes INTEGER NOT NULL DEFAULT 20,
    voice_enabled INTEGER NOT NULL DEFAULT 1,
    voice_speed REAL NOT NULL DEFAULT 1.0,
    theme TEXT NOT NULL DEFAULT 'lavender',
    notifications_enabled INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    onboarding_completed INTEGER NOT NULL DEFAULT 0,
    current_streak INTEGER NOT NULL DEFAULT 0,
    best_streak INTEGER NOT NULL DEFAULT 0,
    last_streak_date TEXT
);

INSERT INTO student_profiles_new (
    id, name, grade, daily_goal_minutes, voice_enabled, voice_speed,
    theme, notifications_enabled, updated_at, onboarding_completed,
    current_streak, best_streak, last_streak_date
)
SELECT
    id, name, grade, daily_goal_minutes, voice_enabled, voice_speed,
    theme, notifications_enabled, updated_at, onboarding_completed,
    current_streak, best_streak, last_streak_date
FROM student_profiles;

DROP TABLE student_profiles;
ALTER TABLE student_profiles_new RENAME TO student_profiles;

-- 3. Student ownership on sessions, conversations, saved questions, streaks, and concept progress
ALTER TABLE lesson_sessions ADD COLUMN student_id INTEGER NOT NULL DEFAULT 1;
ALTER TABLE chat_conversations ADD COLUMN student_id INTEGER NOT NULL DEFAULT 1;
ALTER TABLE saved_questions ADD COLUMN student_id INTEGER NOT NULL DEFAULT 1;

CREATE TABLE IF NOT EXISTS streak_events_new (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL DEFAULT 1 REFERENCES student_profiles(id) ON DELETE CASCADE,
    event_date TEXT NOT NULL,
    event_type TEXT NOT NULL CHECK (event_type IN ('completed_lesson', 'knowledge_check')),
    reference_id INTEGER,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (student_id, event_date)
);

INSERT INTO streak_events_new (id, student_id, event_date, event_type, reference_id, created_at)
SELECT id, 1, event_date, event_type, reference_id, created_at FROM streak_events;

DROP TABLE streak_events;
ALTER TABLE streak_events_new RENAME TO streak_events;

CREATE TABLE IF NOT EXISTS concept_progress_new (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL DEFAULT 1 REFERENCES student_profiles(id) ON DELETE CASCADE,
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
    UNIQUE (student_id, canonical_chapter_id, concept_id)
);

INSERT INTO concept_progress_new (
    id, student_id, canonical_chapter_id, concept_id, status,
    attempts_count, correct_count, incorrect_count, hints_used,
    last_student_answer, last_feedback, updated_at
)
SELECT
    id, 1, canonical_chapter_id, concept_id, status,
    attempts_count, correct_count, incorrect_count, hints_used,
    last_student_answer, last_feedback, updated_at
FROM concept_progress;

DROP TABLE concept_progress;
ALTER TABLE concept_progress_new RENAME TO concept_progress;
CREATE INDEX IF NOT EXISTS idx_progress_chap ON concept_progress(student_id, canonical_chapter_id, status);

-- 4. Master Lessons & Slides (reusable, versioned, lease-protected)
CREATE TABLE IF NOT EXISTS master_lessons (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    canonical_chapter_id INTEGER NOT NULL REFERENCES canonical_chapters(id) ON DELETE CASCADE,
    grade TEXT NOT NULL DEFAULT '',
    subject TEXT NOT NULL DEFAULT '',
    book TEXT NOT NULL DEFAULT '',
    chapter_name TEXT NOT NULL DEFAULT '',
    chapter_number TEXT NOT NULL DEFAULT '',
    curriculum_version INTEGER NOT NULL DEFAULT 1,
    lesson_version INTEGER NOT NULL DEFAULT 1,
    lesson_order INTEGER NOT NULL DEFAULT 0,
    language TEXT NOT NULL DEFAULT 'English',
    status TEXT NOT NULL DEFAULT 'ready' CHECK (status IN ('generating', 'ready', 'failed', 'superseded')),
    is_active INTEGER NOT NULL DEFAULT 1,
    lease_token TEXT,
    lease_expires_at TEXT,
    title TEXT NOT NULL DEFAULT '',
    topics_json TEXT NOT NULL DEFAULT '[]',
    objectives_json TEXT NOT NULL DEFAULT '[]',
    estimated_minutes INTEGER NOT NULL DEFAULT 10,
    concepts_json TEXT NOT NULL DEFAULT '[]',
    recap_summary TEXT NOT NULL DEFAULT '',
    source_origin TEXT NOT NULL DEFAULT 'ai_independent' CHECK (source_origin IN ('source_derived', 'ai_independent')),
    source_reference TEXT NOT NULL DEFAULT '',
    model_used TEXT NOT NULL DEFAULT '',
    prompt_hash TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (canonical_chapter_id, curriculum_version, lesson_version, lesson_order, language)
);

CREATE TABLE IF NOT EXISTS master_lesson_slides (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    master_lesson_id INTEGER NOT NULL REFERENCES master_lessons(id) ON DELETE CASCADE,
    slide_order INTEGER NOT NULL,
    slide_type TEXT NOT NULL CHECK (
        slide_type IN (
            'introduction', 'concept_explanation', 'definition', 'diagram',
            'comparison', 'step_by_step', 'worked_example', 'real_world_application',
            'mcq', 'true_false', 'short_answer', 'knowledge_check', 'recap'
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
    source_origin TEXT NOT NULL DEFAULT 'ai_independent' CHECK (source_origin IN ('source_derived', 'ai_independent')),
    UNIQUE (master_lesson_id, slide_order)
);

-- 5. Independently Versioned Visual Assets per Master Slide
CREATE TABLE IF NOT EXISTS master_slide_visuals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    master_slide_id INTEGER NOT NULL REFERENCES master_lesson_slides(id) ON DELETE CASCADE,
    visual_version INTEGER NOT NULL DEFAULT 1,
    language TEXT NOT NULL DEFAULT 'English',
    status TEXT NOT NULL DEFAULT 'ready' CHECK (status IN ('generating', 'ready', 'failed', 'superseded')),
    is_active INTEGER NOT NULL DEFAULT 1,
    whiteboard_json TEXT NOT NULL DEFAULT '{}',
    scene_3d_json TEXT,
    diagram_spec TEXT NOT NULL DEFAULT '',
    understanding_question TEXT NOT NULL DEFAULT '',
    model_used TEXT NOT NULL DEFAULT '',
    prompt_hash TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (master_slide_id, visual_version, language)
);

-- 6. Bind lesson_sessions to exact Master Lesson version & isolate personalized visuals
ALTER TABLE lesson_sessions ADD COLUMN master_lesson_id INTEGER REFERENCES master_lessons(id) ON DELETE SET NULL;
ALTER TABLE lesson_sessions ADD COLUMN master_lesson_version INTEGER NOT NULL DEFAULT 1;

ALTER TABLE classroom_visuals_cache ADD COLUMN session_id INTEGER REFERENCES lesson_sessions(id) ON DELETE CASCADE;
ALTER TABLE classroom_visuals_cache ADD COLUMN is_personalized INTEGER NOT NULL DEFAULT 0;

CREATE INDEX IF NOT EXISTS idx_master_lessons_lookup
    ON master_lessons(canonical_chapter_id, curriculum_version, language, is_active, status);
CREATE INDEX IF NOT EXISTS idx_master_slides_lesson
    ON master_lesson_slides(master_lesson_id, slide_order);
CREATE INDEX IF NOT EXISTS idx_master_slide_visuals_lookup
    ON master_slide_visuals(master_slide_id, language, is_active, status);
CREATE INDEX IF NOT EXISTS idx_sessions_student
    ON lesson_sessions(student_id, status, updated_at DESC);

-- 7. Migrate existing chapter_lessons & lesson_slides into master_lessons & master_lesson_slides
INSERT OR IGNORE INTO master_lessons (
    id, canonical_chapter_id, grade, subject, book, chapter_name, chapter_number,
    curriculum_version, lesson_version, lesson_order, language, status, is_active,
    title, topics_json, objectives_json, estimated_minutes, concepts_json,
    recap_summary, source_origin, source_reference, created_at, updated_at
)
SELECT
    cl.id,
    cl.canonical_chapter_id,
    g.name,
    s.name,
    b.name,
    cc.chapter_name,
    COALESCE(cc.chapter_number, ''),
    cc.curriculum_version,
    1,
    cl.lesson_order,
    cl.language,
    'ready',
    1,
    cl.title,
    cl.topics_json,
    cl.objectives_json,
    cl.estimated_minutes,
    cl.concepts_json,
    cl.recap_summary,
    cl.source_origin,
    cl.source_reference,
    cl.created_at,
    cl.created_at
FROM chapter_lessons cl
JOIN canonical_chapters cc ON cc.id = cl.canonical_chapter_id
JOIN books b ON b.id = cc.book_id
JOIN subjects s ON s.id = b.subject_id
JOIN grades g ON g.id = s.grade_id;

INSERT OR IGNORE INTO master_lesson_slides (
    id, master_lesson_id, slide_order, slide_type, title, content_json,
    narration_text, diagram_spec, question_json, hint_1, hint_2,
    simpler_explanation, source_origin
)
SELECT
    ls.id, ls.lesson_id, ls.slide_order, ls.slide_type, ls.title, ls.content_json,
    ls.narration_text, ls.diagram_spec, ls.question_json, ls.hint_1, ls.hint_2,
    ls.simpler_explanation, ls.source_origin
FROM lesson_slides ls
WHERE EXISTS (SELECT 1 FROM master_lessons ml WHERE ml.id = ls.lesson_id);

UPDATE lesson_sessions
SET master_lesson_id = current_lesson_id,
    master_lesson_version = 1
WHERE current_lesson_id IS NOT NULL
  AND EXISTS (SELECT 1 FROM master_lessons ml WHERE ml.id = lesson_sessions.current_lesson_id);

-- 8. Re-point slide_attempts.slide_id FK to master_lesson_slides(id)
CREATE TABLE IF NOT EXISTS slide_attempts_new (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES lesson_sessions(id) ON DELETE CASCADE,
    slide_id INTEGER NOT NULL REFERENCES master_lesson_slides(id) ON DELETE CASCADE,
    student_answer TEXT NOT NULL,
    is_correct INTEGER NOT NULL,
    feedback TEXT NOT NULL DEFAULT '',
    hints_used INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

INSERT INTO slide_attempts_new (id, session_id, slide_id, student_answer, is_correct, feedback, hints_used, created_at)
SELECT id, session_id, slide_id, student_answer, is_correct, feedback, hints_used, created_at
FROM slide_attempts
WHERE EXISTS (SELECT 1 FROM master_lesson_slides ms WHERE ms.id = slide_attempts.slide_id);

DROP TABLE slide_attempts;
ALTER TABLE slide_attempts_new RENAME TO slide_attempts;
CREATE INDEX IF NOT EXISTS idx_slide_attempts_sess ON slide_attempts(session_id, slide_id);
