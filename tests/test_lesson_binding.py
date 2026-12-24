"""Regression: a session that reuses an existing master lesson must be bound to it."""

import json
import os
import tempfile
import unittest

from mimo_curriculum.db import apply_migrations, get_connection
from mimo_curriculum.lesson_planner import load_lesson_bundle
from mimo_curriculum.loader import load_v2_manifest


def _manifest(path: str) -> None:
    chapter = {
        "chapter": "Linear Equations",
        "chapter_number": 1,
        "chapter_orders": [0],
        "source_row_count": 1,
        "source_records": [
            {"source_row_index": 1, "row_order": 0, "series": "x", "kit_name": "k", "sku_name": "s", "created_at": "2024-01-01"}
        ],
        "resources": {},
    }
    data = {
        "schema_version": "v2",
        "classes": [{"class": "Grade 5", "subjects": [{"subject": "Mathematics", "books": [{"book": "Maths", "chapters": [chapter]}]}]}],
        "current_affairs": [],
    }
    with open(path, "w") as fh:
        json.dump(data, fh)


class TestLessonBinding(unittest.TestCase):
    def test_reused_master_lesson_sets_total_steps_to_slide_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "t.db")
            manifest = os.path.join(tmp, "m.json")
            _manifest(manifest)
            conn = get_connection(db_path)
            apply_migrations(conn)
            load_v2_manifest(conn, manifest)

            cid = conn.execute("SELECT id FROM canonical_chapters LIMIT 1").fetchone()["id"]
            cur = conn.execute(
                "INSERT INTO master_lessons (canonical_chapter_id, grade, subject, book, chapter_name, title, status, is_active, language) "
                "VALUES (?, 'Grade 5', 'Mathematics', 'Maths', 'Linear Equations', 'L', 'ready', 1, 'English')",
                (cid,),
            )
            mid = cur.lastrowid
            for i in range(5):
                conn.execute(
                    "INSERT INTO master_lesson_slides (master_lesson_id, slide_order, slide_type, title) VALUES (?, ?, 'concept_explanation', ?)",
                    (mid, i, f"S{i}"),
                )
            conn.execute(
                "INSERT INTO lesson_sessions (student_id, canonical_chapter_id, grade, subject, book, chapter, chapter_number, mode, preferred_language, status, current_step_index, total_steps, progress_percent) "
                "VALUES (?, ?, 'Grade 5', 'Mathematics', 'Maths', 'Linear Equations', '1', 'lesson', 'English', 'in_progress', 0, 3, 0)",
                (1, cid),
            )
            session_id = conn.execute("SELECT id FROM lesson_sessions").fetchone()["id"]
            conn.commit()

            bundle = load_lesson_bundle(conn, session_id)

            self.assertEqual(len(bundle["slides"]), 5)
            self.assertEqual(bundle["session"]["total_steps"], 5)
            self.assertEqual(bundle["session"]["master_lesson_id"], mid)
            conn.close()


if __name__ == "__main__":
    unittest.main()
