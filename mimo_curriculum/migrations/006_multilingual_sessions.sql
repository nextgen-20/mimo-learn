-- Add preferred_language persistence to lesson_sessions and chat_conversations (v6)

ALTER TABLE lesson_sessions ADD COLUMN preferred_language TEXT NOT NULL DEFAULT 'English';
ALTER TABLE chat_conversations ADD COLUMN preferred_language TEXT NOT NULL DEFAULT 'English';
