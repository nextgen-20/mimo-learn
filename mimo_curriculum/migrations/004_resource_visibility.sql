-- Add reversible student_visible & visibility_reason columns (v4)

ALTER TABLE resources ADD COLUMN student_visible INTEGER NOT NULL DEFAULT 1;
ALTER TABLE resources ADD COLUMN visibility_reason TEXT NOT NULL DEFAULT 'eligible';

ALTER TABLE current_affairs ADD COLUMN student_visible INTEGER NOT NULL DEFAULT 1;
ALTER TABLE current_affairs ADD COLUMN visibility_reason TEXT NOT NULL DEFAULT 'eligible';

CREATE INDEX IF NOT EXISTS idx_resources_visible ON resources(canonical_chapter_id, student_visible);
