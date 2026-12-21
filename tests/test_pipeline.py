"""Phase 5 validation tests for the Mimo Curriculum Knowledge Ingestion Pipeline."""

import json
import os
import tempfile
import threading
import unittest
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from mimo_curriculum.api import (
    get_chapter_resources,
    get_chapter_teaching_outline,
    get_grade_subjects_and_books,
    list_chapters,
    record_resource_processing_status,
    retrieve_knowledge_for_question,
)
from mimo_curriculum.cleanup import apply_resource_cleanup
from mimo_curriculum.db import apply_migrations, get_connection
from mimo_curriculum.extractor import extract_knowledge_for_processed_resources
from mimo_curriculum.lesson_planner import estimate_lesson_duration_minutes
from mimo_curriculum.llm_gateway import GatewayConfig, LLMGateway, ProviderUnavailableError
from mimo_curriculum.loader import load_v2_manifest
from mimo_curriculum.pipeline import DEFAULT_DB, DEFAULT_MANIFEST, run_pipeline
from mimo_curriculum.processors import run_resource_ingestion
from mimo_curriculum.streaks import record_qualifying_streak_activity, refresh_profile_streaks
from mimo_curriculum.teaching_engine import TeachingEngine


class TestMimoCurriculumPipeline(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "test_mimo.db")

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_full_v2_manifest_load_idempotency_and_api_queries(self):
        res = run_pipeline(db_path=self.db_path, manifest_path=DEFAULT_MANIFEST)
        totals = res["db_totals"]

        self.assertEqual(totals["grades"], 16)
        self.assertEqual(totals["subjects"], 163)
        self.assertEqual(totals["books"], 350)
        self.assertEqual(totals["canonical_chapters"], 5953)
        self.assertEqual(totals["chapter_source_records"], 7055)
        self.assertEqual(totals["resources"], 84660)
        self.assertEqual(totals["current_affairs"], 32)
        self.assertEqual(totals["extracted_knowledge"], 0)
        self.assertEqual(res["status_breakdown"].get("Processed", 0), 0)
        self.assertEqual(res["status_breakdown"].get("Permission required"), 53897)
        self.assertEqual(res["status_breakdown"].get("Unsupported"), 30763)

        # Idempotency & SQLite integrity checks
        conn = get_connection(self.db_path)
        try:
            load_v2_manifest(conn, DEFAULT_MANIFEST)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM canonical_chapters").fetchone()[0], 5953)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM chapter_source_records").fetchone()[0], 7055)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM resources").fetchone()[0], 84660)
            self.assertEqual(conn.execute("PRAGMA integrity_check;").fetchone()[0], "ok")
            self.assertEqual(conn.execute("PRAGMA foreign_key_check;").fetchall(), [])

            # Integration API checks on real v2 data
            g5_subjects = get_grade_subjects_and_books(conn, "Grade 5")
            self.assertEqual(len(g5_subjects), 12)
            g5_sci_chapters = list_chapters(conn, "Grade 5", "Science", book="Ignite Science")
            self.assertGreaterEqual(len(g5_sci_chapters), 10)
            rep_resources = get_chapter_resources(
                conn, "Grade 5", "Science", "Ignite Science", "Reproduction in Plants"
            )
            self.assertGreaterEqual(len(rep_resources), 12)
            outline = get_chapter_teaching_outline(
                conn, "Grade 5", "Science", "Ignite Science", "Reproduction in Plants"
            )
            self.assertFalse(outline["curriculum_content_ready"])
        finally:
            conn.close()

    def test_authorized_processors_extraction_and_cross_grade_retrieval(self):
        conn = get_connection(self.db_path)
        try:
            apply_migrations(conn)
            # Seed Grade 5 Science & Grade 10 Maths
            for idx, (gname, sname, bname, cname) in enumerate([
                ("Grade 5", "Science", "Ignite Science", "Reproduction in Plants"),
                ("Grade 10", "Maths", "Laboratory Manual Maths", "Linear Equations"),
            ]):
                conn.execute("INSERT INTO grades (name, sort_order) VALUES (?, ?)", (gname, idx))
                g_id = conn.execute("SELECT id FROM grades WHERE name=?", (gname,)).fetchone()[0]
                conn.execute("INSERT INTO subjects (grade_id, name) VALUES (?, ?)", (g_id, sname))
                s_id = conn.execute("SELECT id FROM subjects WHERE grade_id=?", (g_id,)).fetchone()[0]
                conn.execute("INSERT INTO books (subject_id, name) VALUES (?, ?)", (s_id, bname))
                b_id = conn.execute("SELECT id FROM books WHERE subject_id=?", (s_id,)).fetchone()[0]
                conn.execute(
                    "INSERT INTO canonical_chapters (book_id, chapter_name, chapter_number, source_row_count) "
                    "VALUES (?, ?, '1', 1)",
                    (b_id, cname),
                )
                c_id = conn.execute("SELECT id FROM canonical_chapters WHERE book_id=?", (b_id,)).fetchone()[0]
                conn.execute(
                    "INSERT INTO chapter_source_records (canonical_chapter_id, source_row_index, row_order, sku_name) "
                    "VALUES (?, ?, 1, 'SKU-TEST')",
                    (c_id, idx),
                )

            c5 = conn.execute("SELECT id FROM canonical_chapters WHERE chapter_name='Reproduction in Plants'").fetchone()[0]
            sr5 = conn.execute("SELECT id FROM chapter_source_records WHERE source_row_index=0").fetchone()[0]
            c10 = conn.execute("SELECT id FROM canonical_chapters WHERE chapter_name='Linear Equations'").fetchone()[0]
            sr10 = conn.execute("SELECT id FROM chapter_source_records WHERE source_row_index=1").fetchone()[0]

            # Grade 5: authorized flipbook + authorized VTT video transcript + restricted worksheet
            conn.execute(
                "INSERT INTO resources (canonical_chapter_id, source_record_id, resource_type, column_name, "
                "label, raw_value, classification, platform, processing_status, content_import_authorized, source_reference) "
                "VALUES (?, ?, 'flipbook', 'flipbooks_link', 'Flipbook', 'https://auth.example/g5_sci.pdf', "
                "'valid_http_url', 'FlipHTML5', 'Pending', 1, 'ref|g5|flipbook')",
                (c5, sr5),
            )
            conn.execute(
                "INSERT INTO resources (canonical_chapter_id, source_record_id, resource_type, column_name, "
                "label, raw_value, classification, platform, processing_status, content_import_authorized, source_reference) "
                "VALUES (?, ?, 'video', 'videos_link', 'Video', 'https://auth.example/g5_vid.vtt', "
                "'valid_http_url', 'YouTube', 'Pending', 1, 'ref|g5|video')",
                (c5, sr5),
            )
            conn.execute(
                "INSERT INTO resources (canonical_chapter_id, source_record_id, resource_type, column_name, "
                "label, raw_value, classification, platform, processing_status, content_import_authorized, source_reference) "
                "VALUES (?, ?, 'worksheet', 'worksheets_link', 'Worksheet', 'https://restricted.example/ws.pdf', "
                "'valid_http_url', 'Google Drive', 'Pending', 1, 'ref|g5|ws')",
                (c5, sr5),
            )
            # Grade 10: authorized lesson plan
            conn.execute(
                "INSERT INTO resources (canonical_chapter_id, source_record_id, resource_type, column_name, "
                "label, raw_value, classification, platform, processing_status, content_import_authorized, source_reference) "
                "VALUES (?, ?, 'lesson-plan', 'lp_ak_ws_link', 'Lesson Plan', 'https://auth.example/g10_lp.txt', "
                "'valid_http_url', 'Google Drive', 'Pending', 1, 'ref|g10|lp')",
                (c10, sr10),
            )
            conn.commit()

            def mock_fetcher(url, rtype):
                if "restricted" in url:
                    raise PermissionError("403 Forbidden")
                if "g5_sci.pdf" in url:
                    return (
                        "--- Page 4 ---\n"
                        "Concept: Pollination transfers pollen from anther to stigma.\n"
                        "Definition: Cross-pollination occurs between two different flowers.\n"
                        "--- Page 5 ---\n"
                        "Misconception: Seeds do not always require soil to begin germination.\n"
                        "Practice Question: What are two agents of pollination?"
                    )
                if "g5_vid.vtt" in url:
                    return (
                        "WEBVTT\n\n"
                        "00:01:15.000 --> 00:01:30.000\n"
                        "Example: Insects such as bees carry pollen between flowers."
                    )
                return (
                    "Prerequisite: Understanding linear expressions in one variable.\n"
                    "Formula: a*x + b*y + c = 0 represents a linear equation in two variables.\n"
                    "Subtopic: Graphical solution of simultaneous linear equations."
                )

            summary = run_resource_ingestion(conn, authorized_fetcher=mock_fetcher)
            self.assertEqual(summary["Processed"], 3)
            self.assertEqual(summary["Restricted"], 1)

            extracted = extract_knowledge_for_processed_resources(conn)
            self.assertEqual(extracted, 8)

            # Add an AI supplementary item to verify separation
            conn.execute(
                "INSERT INTO extracted_knowledge (resource_id, canonical_chapter_id, knowledge_type, topic, "
                "title, content, source_excerpt, source_origin, source_reference) "
                "VALUES (NULL, ?, 'explanation', 'Linear Equations', 'AI Tip', 'Plot two points per line.', '', 'ai_supplementary', 'ai|g10')",
                (c10,),
            )
            conn.commit()

            # Grade 5 question retrieval
            g5_hits = retrieve_knowledge_for_question(
                conn, "What is cross-pollination?", grade="Grade 5", subject="Science"
            )
            self.assertGreaterEqual(len(g5_hits), 1)
            self.assertTrue(all(h["grade"] == "Grade 5" for h in g5_hits))
            self.assertTrue(any(h["page_or_timestamp_ref"] == "Page 4" for h in g5_hits))
            self.assertTrue(all(h["source_reference"].startswith("ref|g5|") for h in g5_hits))

            # Video timestamp preservation
            vid_hits = retrieve_knowledge_for_question(
                conn, "bees pollen", grade="Grade 5", chapter="Reproduction in Plants"
            )
            self.assertEqual(vid_hits[0]["page_or_timestamp_ref"], "01:15")

            # Grade 10 question must NOT return Grade 5 pollination results
            g10_hits = retrieve_knowledge_for_question(
                conn, "What is the formula for linear equation?", grade="Grade 10"
            )
            self.assertGreaterEqual(len(g10_hits), 1)
            self.assertTrue(all(h["grade"] == "Grade 10" for h in g10_hits))

            # Teaching outline separates source_derived vs ai_supplementary
            outline = get_chapter_teaching_outline(
                conn, "Grade 10", "Maths", "Laboratory Manual Maths", "Linear Equations"
            )
            self.assertTrue(outline["curriculum_content_ready"])
            self.assertIn("formula", outline["source_derived_outline"])
            self.assertIn("explanation", outline["ai_supplementary_outline"])

            # Recording Processed without text must raise ValueError
            r_ws = conn.execute("SELECT id FROM resources WHERE column_name='worksheets_link'").fetchone()[0]
            with self.assertRaises(ValueError):
                record_resource_processing_status(conn, r_ws, "Processed", extracted_text="   ")
        finally:
            conn.close()

    def test_daily_streaks_consecutive_missed_and_duplicate_days(self):
        conn = get_connection(self.db_path)
        try:
            apply_migrations(conn)
            d1 = date(2026, 12, 10)
            d2 = date(2026, 12, 11)
            d3 = date(2026, 12, 12)

            # Day 1: completed lesson -> streak 1
            s1 = record_qualifying_streak_activity(conn, "completed_lesson", reference_id=1, local_date=d1)
            self.assertEqual(s1["current_streak"], 1)
            self.assertEqual(s1["best_streak"], 1)

            # Same day repeated knowledge check -> still 1 (no duplicate counting)
            s1_dup = record_qualifying_streak_activity(conn, "knowledge_check", reference_id=2, local_date=d1)
            self.assertEqual(s1_dup["current_streak"], 1)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM streak_events").fetchone()[0], 1)

            # Consecutive Day 2 & Day 3 -> streak 2, then 3
            s2 = record_qualifying_streak_activity(conn, "completed_lesson", reference_id=3, local_date=d2)
            self.assertEqual(s2["current_streak"], 2)
            s3 = record_qualifying_streak_activity(conn, "knowledge_check", reference_id=4, local_date=d3)
            self.assertEqual(s3["current_streak"], 3)
            self.assertEqual(s3["best_streak"], 3)

            # Missed Day 4, checking on Day 5 -> current_streak resets to 0, best_streak stays 3
            missed = refresh_profile_streaks(conn, today=d3 + timedelta(days=2))
            self.assertEqual(missed["current_streak"], 0)
            self.assertEqual(missed["best_streak"], 3)

            # Non-qualifying event type must fail
            with self.assertRaises(ValueError):
                record_qualifying_streak_activity(conn, "in_progress", local_date=d3)
        finally:
            conn.close()

    def test_resource_cleanup_allowlist_flipbooks_and_deduplication(self):
        conn = get_connection(DEFAULT_DB)
        try:
            # Verify all 16 grades exist and source records remain intact
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM grades").fetchone()[0], 16)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM chapter_source_records").fetchone()[0], 7055)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM resources").fetchone()[0], 84660)

            # Verify no qr-code, no non-URLs, and no duplicate per-chapter cards are student_visible=1
            bad_visible = conn.execute(
                "SELECT COUNT(*) FROM resources WHERE student_visible = 1 "
                "AND (resource_type = 'qr-code' OR classification != 'valid_http_url')"
            ).fetchone()[0]
            self.assertEqual(bad_visible, 0)

            dup_visible = conn.execute(
                "SELECT COUNT(*) FROM ("
                "  SELECT canonical_chapter_id, resource_type, raw_value, COUNT(*) c "
                "  FROM resources WHERE student_visible = 1 "
                "  GROUP BY canonical_chapter_id, resource_type, raw_value HAVING c > 1"
                ")"
            ).fetchone()[0]
            self.assertEqual(dup_visible, 0)

            # Flipbooks with valid URLs are preserved, and Permission required resources are retained
            fb_visible = conn.execute(
                "SELECT COUNT(*) FROM resources WHERE student_visible = 1 AND resource_type = 'flipbook'"
            ).fetchone()[0]
            self.assertGreater(fb_visible, 5000)

            # Verify API filtering on a real chapter
            rep = get_chapter_resources(conn, "Grade 5", "Science", "Discover Science", "Reproduction in Plants")
            self.assertTrue(all(r["resource_type"] != "qr-code" for r in rep))
            self.assertTrue(any(r["resource_type"] == "flipbook" for r in rep))

            # Verify Pending resource is NOT excluded by cleanup
            apply_migrations(conn)
            test_conn = get_connection(self.db_path)
            apply_migrations(test_conn)
            test_conn.execute("INSERT INTO grades (name, sort_order) VALUES ('Grade 1', 1)")
            gid = test_conn.execute("SELECT id FROM grades").fetchone()[0]
            test_conn.execute("INSERT INTO subjects (grade_id, name) VALUES (?, 'Maths')", (gid,))
            sid = test_conn.execute("SELECT id FROM subjects").fetchone()[0]
            test_conn.execute("INSERT INTO books (subject_id, name) VALUES (?, 'Book 1')", (sid,))
            bid = test_conn.execute("SELECT id FROM books").fetchone()[0]
            test_conn.execute("INSERT INTO canonical_chapters (book_id, chapter_name) VALUES (?, 'Ch 1')", (bid,))
            cid = test_conn.execute("SELECT id FROM canonical_chapters").fetchone()[0]
            test_conn.execute("INSERT INTO chapter_source_records (canonical_chapter_id, source_row_index) VALUES (?, 1)", (cid,))
            srid = test_conn.execute("SELECT id FROM chapter_source_records").fetchone()[0]
            test_conn.execute(
                "INSERT INTO resources (canonical_chapter_id, source_record_id, resource_type, column_name, label, raw_value, classification, processing_status, source_reference) "
                "VALUES (?, ?, 'video', 'videos_link', 'Video', 'https://example.com/v', 'valid_http_url', 'Pending', 'ref|1')",
                (cid, srid),
            )
            test_conn.execute(
                "INSERT INTO resources (canonical_chapter_id, source_record_id, resource_type, column_name, label, raw_value, classification, processing_status, source_reference) "
                "VALUES (?, ?, 'qr-code', 'qr_link', 'QR Code', 'https://example.com/qr', 'valid_http_url', 'Pending', 'ref|2')",
                (cid, srid),
            )
            test_conn.commit()
            res_stats = apply_resource_cleanup(test_conn)
            self.assertEqual(res_stats["resources_retained"], 1)
            self.assertEqual(res_stats["resources_excluded"], 1)
            test_conn.close()
        finally:
            conn.close()

    def test_llm_gateway_discovery_fallback_and_teaching_engine(self):
        # 1. Unconfigured gateway must fail closed
        unconfigured = LLMGateway(GatewayConfig(base_url="", api_key=""))
        with self.assertRaises(ProviderUnavailableError) as ctx:
            unconfigured.discover_models()
        self.assertEqual(ctx.exception.code, "provider_not_configured")

        # 2. Spin up a real local OpenAI-compatible HTTP server to test discovery, pricing filter & fallback
        calls = []

        class GatewayStubHandler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                pass

            def do_GET(self):
                if self.path == "/models":
                    payload = {
                        "data": [
                            {"id": "paid/gpt-pro", "pricing": {"prompt": "0.01", "completion": "0.03"}},
                            {"id": "free/llama-3.3-70b-instruct:free", "pricing": {"prompt": "0", "completion": "0"}},
                            {"id": "free/qwen-2.5-7b-instruct:free", "pricing": {"prompt": "0", "completion": "0"}},
                            {"id": "free/gemma-2-27b:free", "is_free": True},
                        ]
                    }
                    body = json.dumps(payload).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                req_body = json.loads(self.rfile.read(length).decode())
                model = req_body["model"]
                calls.append(model)
                # Simulate rate limit on primary model to verify fallback to free/gemma-2-27b:free
                if model == "free/llama-3.3-70b-instruct:free":
                    self.send_response(429)
                    self.end_headers()
                    self.wfile.write(b"rate limited")
                    return

                user_msg = req_body["messages"][-1]["content"]
                if "concepts" in user_msg:
                    content = json.dumps({
                        "concepts": [
                            {
                                "title": "What is Pollination?",
                                "explanation": "Pollination moves pollen to the stigma.",
                                "everyday_example": "A bee visiting flowers.",
                                "visual_diagram_data": "Anther -> Bee -> Stigma",
                                "check_question": "What carries pollen?",
                                "expected_answer_points": "bees, wind, insects",
                                "hint_1": "Think of flying insects.",
                                "hint_2": "They collect nectar.",
                                "simpler_explanation": "Pollen travels from one flower part to another.",
                                "simpler_example": "A butterfly dusting flower powder.",
                            }
                        ]
                    })
                elif "Evaluate constructively" in user_msg:
                    ans_line = user_msg.split("Student's answer:")[-1].lower()
                    is_ok = "bee" in ans_line
                    content = json.dumps({
                        "is_correct": is_ok,
                        "feedback": "Great job!" if is_ok else "Close! Think about insects.",
                        "suggest_simpler": not is_ok,
                    })
                else:
                    content = "Let's walk through it step by step: bees transfer pollen."

                resp = {"choices": [{"message": {"content": content}}]}
                body = json.dumps(resp).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        srv = ThreadingHTTPServer(("127.0.0.1", 0), GatewayStubHandler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()

        conn = get_connection(self.db_path)
        try:
            apply_migrations(conn)
            gw = LLMGateway(GatewayConfig(base_url=f"http://127.0.0.1:{port}", api_key="test-key", max_retries=0))
            summary = gw.discover_models()
            self.assertEqual(summary["verified_free_models"], 3)
            self.assertNotIn("paid/gpt-pro", summary["fallback_models"] + [summary["primary_model"], summary["lightweight_model"]])
            self.assertEqual(summary["primary_model"], "free/llama-3.3-70b-instruct:free")
            self.assertEqual(summary["lightweight_model"], "free/qwen-2.5-7b-instruct:free")

            # Seed chapter & session
            conn.execute("INSERT INTO grades (name, sort_order) VALUES ('Grade 5', 1)")
            gid = conn.execute("SELECT id FROM grades").fetchone()[0]
            conn.execute("INSERT INTO subjects (grade_id, name) VALUES (?, 'Science')", (gid,))
            sid_subj = conn.execute("SELECT id FROM subjects").fetchone()[0]
            conn.execute("INSERT INTO books (subject_id, name) VALUES (?, 'Ignite Science')", (sid_subj,))
            bid = conn.execute("SELECT id FROM books").fetchone()[0]
            conn.execute("INSERT INTO canonical_chapters (book_id, chapter_name) VALUES (?, 'Reproduction in Plants')", (bid,))
            cid = conn.execute("SELECT id FROM canonical_chapters").fetchone()[0]
            conn.execute(
                "INSERT INTO lesson_sessions (canonical_chapter_id, grade, subject, book, chapter, status) "
                "VALUES (?, 'Grade 5', 'Science', 'Ignite Science', 'Reproduction in Plants', 'in_progress')",
                (cid,),
            )
            sess_id = conn.execute("SELECT id FROM lesson_sessions").fetchone()[0]
            conn.commit()

            engine = TeachingEngine(gw)
            state = engine.ensure_chapter_outline(conn, sess_id)
            self.assertEqual(len(state["concepts"]), 1)
            # Primary 429 triggered fallback to free/gemma-2-27b:free
            self.assertIn("free/gemma-2-27b:free", calls)
            concept_id = state["concepts"][0]["id"]

            # Wrong answer -> needs_revision
            ev_bad = engine.evaluate_student_answer(conn, sess_id, concept_id, "rocks")
            self.assertFalse(ev_bad["is_correct"])
            self.assertEqual(ev_bad["concept_progress"]["status"], "needs_revision")

            # Hint & Simpler
            h = engine.request_hint(conn, sess_id, concept_id)
            self.assertEqual(h["concept_progress"]["hints_used"], 1)
            simp = engine.request_simpler_explanation(conn, sess_id, concept_id)
            self.assertTrue(bool(simp["simpler_explanation"]))

            # 1st correct answer -> NOT mastered yet ('introduced')
            ev1 = engine.evaluate_student_answer(conn, sess_id, concept_id, "bees")
            self.assertTrue(ev1["is_correct"])
            self.assertEqual(ev1["concept_progress"]["status"], "introduced")

            # 2nd correct answer -> 'understood'
            ev2 = engine.evaluate_student_answer(conn, sess_id, concept_id, "bees and insects")
            self.assertEqual(ev2["concept_progress"]["status"], "understood")

            # Attachment honesty
            att_res = engine.answer_tutor_question(conn, question="Check this", attachment_name="hw.pdf")
            self.assertEqual(att_res["response_kind"], "attachment_extraction_unavailable")

            # Complete lesson -> updates streak
            done = engine.complete_lesson(conn, sess_id)
            self.assertEqual(done["session"]["status"], "completed")
            self.assertEqual(done["streak"]["current_streak"], 1)
        finally:
            conn.close()
            srv.shutdown()

    def test_multilingual_switching_persistence_and_arabic_rejection(self):
        seen_calls = []

        class MultilingualStubHandler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                pass

            def do_GET(self):
                if self.path == "/models":
                    payload = {
                        "data": [
                            {"id": "free/primary-arabic:free", "is_free": True},
                            {"id": "free/fallback-hindi:free", "is_free": True},
                        ]
                    }
                    body = json.dumps(payload).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                req_body = json.loads(self.rfile.read(length).decode())
                model = req_body["model"]
                sys_msg = req_body["messages"][0]["content"]
                seen_calls.append((model, sys_msg))

                # Primary model outputs Arabic on first Hindi attempt or 429s to test fallback language propagation
                if "Devanagari" in sys_msg and "CRITICAL RETRY" not in sys_msg:
                    content = "مرحبا! هذا شرح باللغة العربية."
                elif "Devanagari" in sys_msg or "Hindi" in sys_msg:
                    content = "पौधों में परागण (Pollination) एक महत्वपूर्ण प्रक्रिया है।"
                else:
                    content = "Pollination is the transfer of pollen in plants."

                resp = {"choices": [{"message": {"content": content}}]}
                body = json.dumps(resp).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        srv = ThreadingHTTPServer(("127.0.0.1", 0), MultilingualStubHandler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()

        conn = get_connection(self.db_path)
        try:
            apply_migrations(conn)
            gw = LLMGateway(GatewayConfig(base_url=f"http://127.0.0.1:{port}", api_key="k", max_retries=0))
            gw.discover_models()

            conn.execute("INSERT INTO grades (name, sort_order) VALUES ('Grade 5', 1)")
            gid = conn.execute("SELECT id FROM grades").fetchone()[0]
            conn.execute("INSERT INTO subjects (grade_id, name) VALUES (?, 'Science')", (gid,))
            sid_subj = conn.execute("SELECT id FROM subjects").fetchone()[0]
            conn.execute("INSERT INTO books (subject_id, name) VALUES (?, 'Ignite Science')", (sid_subj,))
            bid = conn.execute("SELECT id FROM books").fetchone()[0]
            conn.execute("INSERT INTO canonical_chapters (book_id, chapter_name) VALUES (?, 'Reproduction in Plants')", (bid,))
            cid = conn.execute("SELECT id FROM canonical_chapters").fetchone()[0]
            conn.execute(
                "INSERT INTO lesson_sessions (canonical_chapter_id, grade, subject, book, chapter, status) "
                "VALUES (?, 'Grade 5', 'Science', 'Ignite Science', 'Reproduction in Plants', 'in_progress')",
                (cid,),
            )
            sess_id = conn.execute("SELECT id FROM lesson_sessions").fetchone()[0]
            conn.commit()

            engine = TeachingEngine(gw)
            # 1. Start in English
            r1 = engine.answer_tutor_question(conn, question="hi", session_id=sess_id)
            self.assertEqual(r1["preferred_language"], "English")

            # 2. Switch to Hindi -> Arabic first attempt is rejected, retry succeeds in Devanagari Hindi
            r2 = engine.answer_tutor_question(conn, question="in hindi", session_id=sess_id)
            self.assertEqual(r2["preferred_language"], "Hindi")
            self.assertIn("पौधों", r2["reply"])

            # 3. Subsequent message remembers Hindi from DB session (simulating resume)
            r3 = engine.answer_tutor_question(conn, question="Explain this chapter", session_id=sess_id)
            self.assertEqual(r3["preferred_language"], "Hindi")
            self.assertIn("पौधों", r3["reply"])

            # 4. Switch back to English
            r4 = engine.answer_tutor_question(conn, question="in english", session_id=sess_id)
            self.assertEqual(r4["preferred_language"], "English")
            self.assertIn("Pollination", r4["reply"])
        finally:
            conn.close()
            srv.shutdown()

    def test_lesson_planner_slides_duration_and_persistence(self):
        # Dynamic duration scales with slide count & types
        short_dur = estimate_lesson_duration_minutes([
            {"slide_type": "introduction", "narration_text": "Welcome to exponents."},
            {"slide_type": "recap", "narration_text": "Great job today."},
        ])
        long_dur = estimate_lesson_duration_minutes([
            {"slide_type": "introduction", "narration_text": " ".join(["word"] * 120)},
            {"slide_type": "diagram", "narration_text": " ".join(["word"] * 120)},
            {"slide_type": "worked_example", "narration_text": " ".join(["word"] * 120)},
            {"slide_type": "mcq", "narration_text": " ".join(["word"] * 120)},
            {"slide_type": "short_answer", "narration_text": " ".join(["word"] * 120)},
            {"slide_type": "knowledge_check", "narration_text": " ".join(["word"] * 120)},
            {"slide_type": "recap", "narration_text": " ".join(["word"] * 120)},
        ])
        self.assertGreater(long_dur, short_dur)

        class SlideStubHandler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                pass

            def do_GET(self):
                if self.path == "/models":
                    body = json.dumps({"data": [{"id": "free/test:free", "is_free": True}]}).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                _ = self.rfile.read(length)
                lesson_json = {
                    "title": "Understanding Exponents",
                    "topics": ["Base and Power", "Laws of Exponents"],
                    "objectives": ["Identify base and exponent", "Evaluate powers"],
                    "concepts": ["Base", "Exponent"],
                    "recap_summary": "An exponent shows repeated multiplication.",
                    "slides": [
                        {
                            "slide_type": "introduction",
                            "title": "Welcome to Exponents",
                            "content": {"bullets": ["Learn how powers simplify repeated multiplication."]},
                            "narration_text": "Welcome! Today we will learn exponents.",
                            "diagram_spec": "",
                            "question": {},
                            "hint_1": "",
                            "hint_2": "",
                            "simpler_explanation": "",
                        },
                        {
                            "slide_type": "diagram",
                            "title": "Parts of a Power",
                            "content": {"bullets": ["2 is the base, 3 is the exponent."], "formula": "2^3 = 2 × 2 × 2 = 8"},
                            "narration_text": "Look at how 2 is multiplied 3 times.",
                            "diagram_spec": "Base (2) -> Exponent (3) -> 2 × 2 × 2 = 8",
                            "question": {},
                            "hint_1": "",
                            "hint_2": "",
                            "simpler_explanation": "",
                        },
                        {
                            "slide_type": "mcq",
                            "title": "Quick Check",
                            "content": {"bullets": []},
                            "narration_text": "Let's test your understanding.",
                            "diagram_spec": "",
                            "question": {"prompt": "What is 2^3?", "options": ["6", "8", "9"], "correct_answer": "8"},
                            "hint_1": "Multiply 2 × 2 × 2.",
                            "hint_2": "4 × 2 = ?",
                            "simpler_explanation": "Multiply 2 by itself three times.",
                        },
                    ],
                }
                resp = {"choices": [{"message": {"content": json.dumps(lesson_json)}}]}
                body = json.dumps(resp).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        srv = ThreadingHTTPServer(("127.0.0.1", 0), SlideStubHandler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()

        conn = get_connection(self.db_path)
        try:
            apply_migrations(conn)
            gw = LLMGateway(GatewayConfig(base_url=f"http://127.0.0.1:{port}", api_key="k"))
            gw.discover_models()

            conn.execute("INSERT INTO grades (name, sort_order) VALUES ('Grade 8', 1)")
            gid = conn.execute("SELECT id FROM grades").fetchone()[0]
            conn.execute("INSERT INTO subjects (grade_id, name) VALUES (?, 'Maths')", (gid,))
            sid_subj = conn.execute("SELECT id FROM subjects").fetchone()[0]
            conn.execute("INSERT INTO books (subject_id, name) VALUES (?, 'ICSE Maths')", (sid_subj,))
            bid = conn.execute("SELECT id FROM books").fetchone()[0]
            conn.execute("INSERT INTO canonical_chapters (book_id, chapter_name) VALUES (?, 'Exponents (Power)')", (bid,))
            cid = conn.execute("SELECT id FROM canonical_chapters").fetchone()[0]
            conn.execute(
                "INSERT INTO lesson_sessions (canonical_chapter_id, grade, subject, book, chapter, status) "
                "VALUES (?, 'Grade 8', 'Maths', 'ICSE Maths', 'Exponents (Power)', 'in_progress')",
                (cid,),
            )
            sess_id = conn.execute("SELECT id FROM lesson_sessions").fetchone()[0]
            conn.commit()

            engine = TeachingEngine(gw)
            bundle = engine.ensure_slide_lesson(conn, sess_id)
            self.assertEqual(bundle["lesson"]["title"], "Understanding Exponents")
            self.assertEqual(len(bundle["slides"]), 3)

            # Advance to slide 2 (MCQ), request hint, submit wrong then right answer
            adv = engine.advance_slide(conn, sess_id, 2, mark_completed_slide_id=bundle["slides"][0]["id"])
            self.assertEqual(adv["session"]["current_slide_index"], 2)

            mcq_id = bundle["slides"][2]["id"]
            h = engine.request_slide_hint(conn, sess_id, mcq_id)
            self.assertIn("2 × 2 × 2", h["hint"])

            wrong = engine.evaluate_slide_answer(conn, sess_id, mcq_id, "6")
            self.assertFalse(wrong["is_correct"])
            right = engine.evaluate_slide_answer(conn, sess_id, mcq_id, "8")
            self.assertTrue(right["is_correct"])

            # Verify reload persistence
            reloaded = engine.get_slide_classroom_state(conn, sess_id)
            self.assertEqual(reloaded["session"]["current_slide_index"], 2)
            self.assertIn(mcq_id, reloaded["session"]["completed_slides"])
        finally:
            conn.close()
            srv.shutdown()

    def test_multi_model_failover_acceptance_criteria(self):
        """Verify all 8 multi-model failover acceptance criteria sequentially."""
        call_log = []
        mode = {"behavior": "first_429"}

        class FailoverStubHandler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                pass

            def do_GET(self):
                if self.path == "/models":
                    payload = {
                        "data": [
                            {"id": "paid/gpt-pro", "pricing": {"prompt": "0.01", "completion": "0.03"}},
                            {"id": "whisper-large-v3", "object": "model", "active": True},
                            {"id": "meta-llama/llama-prompt-guard-2-86m", "object": "model", "active": True},
                            {"id": "allam-2-7b", "is_free": True, "object": "model"},
                            {"id": "free/model-b:free", "is_free": True, "object": "model"},
                            {"id": "free/model-c:free", "is_free": True, "object": "model"},
                        ]
                    }
                    body = json.dumps(payload).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                req_body = json.loads(self.rfile.read(length).decode())
                model = req_body["model"]
                sys_msg = req_body["messages"][0]["content"]
                call_log.append((model, sys_msg))

                if mode["behavior"] == "first_429" and model == "allam-2-7b":
                    self.send_response(429)
                    self.end_headers()
                    self.wfile.write(b"rate limit on allam-2-7b")
                    return

                if mode["behavior"] == "two_429" and model in ("allam-2-7b", "free/model-b:free"):
                    self.send_response(429)
                    self.end_headers()
                    self.wfile.write(b"rate limit")
                    return

                if mode["behavior"] == "all_down":
                    self.send_response(503)
                    self.end_headers()
                    self.wfile.write(b"unavailable")
                    return

                if mode["behavior"] == "auth_401":
                    self.send_response(401)
                    self.end_headers()
                    self.wfile.write(b"bad key")
                    return

                if "Devanagari" in sys_msg:
                    text = "पौधों में परागण (Pollination) बहुत जरूरी है।"
                else:
                    text = "Exponents show repeated multiplication."

                body = json.dumps({"choices": [{"message": {"content": text}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        srv = ThreadingHTTPServer(("127.0.0.1", 0), FailoverStubHandler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()

        conn = get_connection(self.db_path)
        try:
            apply_migrations(conn)
            gw = LLMGateway(
                GatewayConfig(
                    base_url=f"http://127.0.0.1:{port}",
                    api_key="k",
                    primary_model="allam-2-7b",
                    allow_paid=False,
                )
            )
            summary = gw.discover_models()
            # Paid, audio, and moderation models must never be in eligible pool
            eligible = summary["fallback_models"] + [summary["primary_model"]]
            self.assertNotIn("paid/gpt-pro", eligible)
            self.assertNotIn("whisper-large-v3", eligible)
            self.assertNotIn("meta-llama/llama-prompt-guard-2-86m", eligible)

            # Seed chapter & session in Hindi
            conn.execute("INSERT INTO grades (name, sort_order) VALUES ('Grade 8', 1)")
            gid = conn.execute("SELECT id FROM grades").fetchone()[0]
            conn.execute("INSERT INTO subjects (grade_id, name) VALUES (?, 'Maths')", (gid,))
            sid_subj = conn.execute("SELECT id FROM subjects").fetchone()[0]
            conn.execute("INSERT INTO books (subject_id, name) VALUES (?, 'ICSE Maths')", (sid_subj,))
            bid = conn.execute("SELECT id FROM books").fetchone()[0]
            conn.execute("INSERT INTO canonical_chapters (book_id, chapter_name) VALUES (?, 'Exponents (Power)')", (bid,))
            cid = conn.execute("SELECT id FROM canonical_chapters").fetchone()[0]
            conn.execute(
                "INSERT INTO lesson_sessions (canonical_chapter_id, grade, subject, book, chapter, preferred_language, status) "
                "VALUES (?, 'Grade 8', 'Maths', 'ICSE Maths', 'Exponents (Power)', 'Hindi', 'in_progress')",
                (cid,),
            )
            sess_id = conn.execute("SELECT id FROM lesson_sessions").fetchone()[0]
            conn.commit()

            engine = TeachingEngine(gw)

            # 1-3 & 8: Primary allam-2-7b returns 429 -> falls back to model-b/model-c & preserves Hindi
            res1 = engine.answer_tutor_question(conn, question="Explain this", session_id=sess_id)
            self.assertEqual(res1["preferred_language"], "Hindi")
            self.assertIn("पौधों", res1["reply"])
            self.assertNotEqual(res1["model_used"], "allam-2-7b")
            self.assertIsNotNone(gw.status_summary()["last_fallback_event"])

            # 4: Both allam-2-7b & model-b return 429 -> switches to model-c
            mode["behavior"] = "two_429"
            res2 = engine.answer_tutor_question(conn, question="Explain more", session_id=sess_id)
            self.assertEqual(res2["model_used"], "free/model-c:free")

            # 5: All models unavailable -> clean ProviderUnavailableError
            mode["behavior"] = "all_down"
            with self.assertRaises(ProviderUnavailableError):
                engine.answer_tutor_question(conn, question="Hello", session_id=sess_id)

            # 401 stops immediately without trying all models
            call_log.clear()
            mode["behavior"] = "auth_401"
            with self.assertRaises(ProviderUnavailableError) as auth_ctx:
                gw.chat_completion([{"role": "user", "content": "hi"}])
            self.assertEqual(auth_ctx.exception.code, "auth_failed")
            self.assertEqual(len(call_log), 1)
        finally:
            conn.close()
            srv.shutdown()

    def test_whiteboard_schema_3d_scenes_and_visual_planner_caching(self):
        from mimo_curriculum.llm_gateway import GatewayConfig, LLMGateway
        from mimo_curriculum.scene_generator import build_subject_scene_3d
        from mimo_curriculum.visual_planner import generate_classroom_visuals
        from mimo_curriculum.whiteboard_schema import validate_whiteboard_payload

        # 1. Schema validation & sanitization
        valid_payload = validate_whiteboard_payload({
            "slide_title": "Understanding Exponents",
            "narration": "2 raised to power 3 means 2 times 2 times 2.",
            "elements": [
                {"type": "heading", "text": "Powers and Exponents"},
                {"type": "equation", "latex": "2^3 = 2 \\times 2 \\times 2 = 8"},
                {"type": "annotation", "text": "Exponent = 3"},
                {"type": "highlight", "target": "exponent"},
                {"type": "script", "text": "ignored_unsafe"},
            ],
            "understanding_question": "What is 2^4?",
        })
        self.assertEqual(len(valid_payload["elements"]), 4)
        self.assertEqual(valid_payload["slide_title"], "Understanding Exponents")

        # 2. Subject-aware 3D scene generation + honest None fallback
        exp_scene = build_subject_scene_3d("Maths", "Exponents (Power)", "Cube Power")
        self.assertIsNotNone(exp_scene)
        self.assertGreaterEqual(len(exp_scene["objects"]), 1)

        water_scene = build_subject_scene_3d("Science", "Air and Water", "Water Molecule")
        self.assertIsNotNone(water_scene)
        self.assertTrue(any(o.get("label", "").startswith("Oxygen") for o in water_scene["objects"]))

        bio_scene = build_subject_scene_3d("Biology", "The Cell", "Cell Structure")
        self.assertIsNotNone(bio_scene)
        self.assertTrue(any("Nucleus" in o.get("label", "") for o in bio_scene["objects"]))

        grammar_scene = build_subject_scene_3d("English", "Nouns and Pronouns", "Proper Nouns")
        self.assertIsNone(grammar_scene)

        # 3. visual_planner generation + SQLite cache + Hindi language
        llm_calls = []

        class VisualStubHandler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                pass

            def do_GET(self):
                body = json.dumps({"data": [{"id": "free/visual-model:free"}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                req = json.loads(self.rfile.read(length).decode())
                llm_calls.append(req)
                lang_is_hi = "Hindi" in json.dumps(req["messages"])
                payload = {
                    "slide_title": "घातांक (Exponents)" if lang_is_hi else "Exponents (Power)",
                    "narration": "2 की घात 3 का अर्थ 2 गुणा 2 गुणा 2 है।" if lang_is_hi else "2 cubed equals 8.",
                    "elements": [
                        {"type": "heading", "text": "घातांक" if lang_is_hi else "Powers and Exponents"},
                        {"type": "equation", "latex": "2^3 = 8"},
                        {"type": "step", "text": "2 × 2 × 2 = 8"},
                    ],
                    "understanding_question": "3^2 का मान क्या है?" if lang_is_hi else "What is 3^2?",
                }
                body = json.dumps({"choices": [{"message": {"content": json.dumps(payload, ensure_ascii=False)}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        srv = ThreadingHTTPServer(("127.0.0.1", 0), VisualStubHandler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()

        conn = get_connection(self.db_path)
        try:
            apply_migrations(conn)
            gw = LLMGateway(GatewayConfig(base_url=f"http://127.0.0.1:{port}", api_key="k"))
            res1 = generate_classroom_visuals(
                conn,
                gw,
                canonical_chapter_id=None,
                grade="Grade 8",
                subject="Maths",
                book="ICSE Maths",
                chapter="Exponents (Power)",
                topic="Cube Power",
                objective="Understand powers",
                language="en",
            )
            self.assertFalse(res1["cached"])
            self.assertIsNotNone(res1["visual"]["scene_3d"])
            self.assertEqual(len(llm_calls), 1)

            # Second identical call hits SQLite cache without calling LLM
            res2 = generate_classroom_visuals(
                conn,
                gw,
                canonical_chapter_id=None,
                grade="Grade 8",
                subject="Maths",
                book="ICSE Maths",
                chapter="Exponents (Power)",
                topic="Cube Power",
                objective="Understand powers",
                language="en",
            )
            self.assertTrue(res2["cached"])
            self.assertEqual(len(llm_calls), 1)

            # Hindi request generates Hindi whiteboard
            res_hi = generate_classroom_visuals(
                conn,
                gw,
                canonical_chapter_id=None,
                grade="Grade 8",
                subject="Maths",
                book="ICSE Maths",
                chapter="Exponents (Power)",
                topic="Cube Power",
                objective="Understand powers",
                language="Hindi",
            )
            self.assertFalse(res_hi["cached"])
            self.assertIn("घातांक", res_hi["visual"]["slide_title"])
        finally:
            conn.close()
            srv.shutdown()

    def test_master_lessons_concurrency_versioning_and_student_isolation(self):
        import time
        from mimo_curriculum.lesson_planner import bump_master_lesson_version
        from mimo_curriculum.llm_gateway import GatewayConfig, LLMGateway
        from mimo_curriculum.teaching_engine import TeachingEngine, _update_concept_mastery
        from mimo_curriculum.visual_planner import generate_classroom_visuals

        llm_calls = {"lesson": 0, "visual": 0, "fail_next": False}
        call_lock = threading.Lock()

        class MasterStubHandler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                pass

            def do_GET(self):
                body = json.dumps({"data": [{"id": "free/master-model:free"}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                req = json.loads(self.rfile.read(length).decode())
                user_msg = req["messages"][-1]["content"]

                if llm_calls["fail_next"]:
                    llm_calls["fail_next"] = False
                    self.send_response(503)
                    self.end_headers()
                    self.wfile.write(b"temporary failure")
                    return

                if "slides" in user_msg:
                    time.sleep(0.15)  # Simulate LLM latency for concurrency test
                    with call_lock:
                        llm_calls["lesson"] += 1
                        n = llm_calls["lesson"]
                    is_hi = "Hindi" in json.dumps(req["messages"])
                    payload = {
                        "title": f"घातांक पाठ v{n}" if is_hi else f"Exponents Master v{n}",
                        "topics": ["Powers"],
                        "objectives": ["Understand powers"],
                        "concepts": ["Base and Exponent"],
                        "recap_summary": "Summary",
                        "slides": [
                            {
                                "slide_type": "introduction",
                                "title": f"Intro v{n}",
                                "content": {"bullets": ["Welcome"]},
                                "narration_text": "यह परिचय है।" if is_hi else "Welcome to powers.",
                                "diagram_spec": "2 -> 2^3",
                                "question": {},
                                "hint_1": "",
                                "hint_2": "",
                                "simpler_explanation": "",
                            },
                            {
                                "slide_type": "mcq",
                                "title": "Quick Check",
                                "content": {"bullets": ["Solve 2^3"]},
                                "narration_text": "सही उत्तर चुनें।" if is_hi else "Pick the right answer.",
                                "diagram_spec": "",
                                "question": {"prompt": "2^3 = ?", "options": ["6", "8", "9", "4"], "correct_answer": "8"},
                                "hint_1": "2 x 2 x 2",
                                "hint_2": "",
                                "simpler_explanation": "Multiply 2 three times.",
                            },
                        ],
                    }
                else:
                    with call_lock:
                        llm_calls["visual"] += 1
                    is_custom = "Student request:" in user_msg
                    payload = {
                        "slide_title": "Custom Visual" if is_custom else "Standard Slide Visual",
                        "narration": "Step by step visual.",
                        "elements": [
                            {"type": "heading", "text": "Powers"},
                            {"type": "equation", "latex": "2^3 = 8"},
                        ],
                        "understanding_question": "What is 2^2?",
                    }

                body = json.dumps({"choices": [{"message": {"content": json.dumps(payload, ensure_ascii=False)}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        srv = ThreadingHTTPServer(("127.0.0.1", 0), MasterStubHandler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()

        conn = get_connection(self.db_path)
        try:
            apply_migrations(conn)
            self.assertEqual(conn.execute("PRAGMA foreign_key_check;").fetchall(), [])

            # Multi-student profiles
            conn.execute("INSERT INTO student_profiles (name, grade) VALUES ('Student Two', 'Grade 8')")
            s2_profile_id = conn.execute("SELECT id FROM student_profiles WHERE name = 'Student Two'").fetchone()[0]

            # Seed chapter & concept
            conn.execute("INSERT INTO grades (name, sort_order) VALUES ('Grade 8', 1)")
            gid = conn.execute("SELECT id FROM grades").fetchone()[0]
            conn.execute("INSERT INTO subjects (grade_id, name) VALUES (?, 'Maths')", (gid,))
            subj_id = conn.execute("SELECT id FROM subjects").fetchone()[0]
            conn.execute("INSERT INTO books (subject_id, name) VALUES (?, 'ICSE Maths')", (subj_id,))
            bid = conn.execute("SELECT id FROM books").fetchone()[0]
            conn.execute("INSERT INTO canonical_chapters (book_id, chapter_name) VALUES (?, 'Exponents (Power)')", (bid,))
            cid = conn.execute("SELECT id FROM canonical_chapters").fetchone()[0]
            conn.execute(
                "INSERT INTO chapter_concepts (canonical_chapter_id, concept_order, title, explanation) "
                "VALUES (?, 0, 'Powers', 'Repeated multiplication')",
                (cid,),
            )
            concept_id = conn.execute("SELECT id FROM chapter_concepts").fetchone()[0]

            # Create two independent student sessions (default total_steps=1 to test total_steps fix)
            conn.execute(
                "INSERT INTO lesson_sessions (student_id, canonical_chapter_id, grade, subject, book, chapter, preferred_language, status, total_steps) "
                "VALUES (1, ?, 'Grade 8', 'Maths', 'ICSE Maths', 'Exponents (Power)', 'English', 'in_progress', 1)",
                (cid,),
            )
            sess1 = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            conn.execute(
                "INSERT INTO lesson_sessions (student_id, canonical_chapter_id, grade, subject, book, chapter, preferred_language, status, total_steps) "
                "VALUES (?, ?, 'Grade 8', 'Maths', 'ICSE Maths', 'Exponents (Power)', 'English', 'in_progress', 1)",
                (s2_profile_id, cid),
            )
            sess2 = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            conn.commit()

            gw = LLMGateway(GatewayConfig(base_url=f"http://127.0.0.1:{port}", api_key="k", max_retries=0))
            engine = TeachingEngine(gw)

            # 5. Concurrent requests produce ONLY ONE Master Lesson generation
            results = []
            def worker(sid):
                c = get_connection(self.db_path)
                try:
                    results.append(TeachingEngine(gw).ensure_slide_lesson(c, sid))
                finally:
                    c.close()

            t1 = threading.Thread(target=worker, args=(sess1,))
            t2 = threading.Thread(target=worker, args=(sess2,))
            t1.start(); t2.start()
            t1.join(); t2.join()

            self.assertEqual(llm_calls["lesson"], 1)
            self.assertEqual(len(results), 2)
            self.assertEqual(results[0]["lesson"]["id"], results[1]["lesson"]["id"])
            # 12. total_steps regression: reused session gets actual slide count (2), not stale 1
            self.assertEqual(results[0]["session"]["total_steps"], 2)
            self.assertEqual(results[1]["session"]["total_steps"], 2)

            # 4. Student isolation: concept_progress & slide_attempts are isolated per student
            _update_concept_mastery(conn, cid, concept_id, student_id=1, is_correct=True)
            _update_concept_mastery(conn, cid, concept_id, student_id=1, is_correct=True)
            _update_concept_mastery(conn, cid, concept_id, student_id=s2_profile_id, is_correct=False)
            p1 = conn.execute("SELECT status FROM concept_progress WHERE student_id = 1").fetchone()["status"]
            p2 = conn.execute("SELECT status FROM concept_progress WHERE student_id = ?", (s2_profile_id,)).fetchone()["status"]
            self.assertEqual(p1, "understood")
            self.assertEqual(p2, "needs_revision")

            slide_id = results[0]["slides"][1]["id"]
            ev1 = engine.evaluate_slide_answer(conn, sess1, slide_id, "8")
            ev2 = engine.evaluate_slide_answer(conn, sess2, slide_id, "6")
            self.assertTrue(ev1["is_correct"])
            self.assertFalse(ev2["is_correct"])

            # 3. Separate Hindi Master Lesson
            conn.execute(
                "INSERT INTO lesson_sessions (student_id, canonical_chapter_id, grade, subject, book, chapter, preferred_language, status) "
                "VALUES (1, ?, 'Grade 8', 'Maths', 'ICSE Maths', 'Exponents (Power)', 'Hindi', 'in_progress')",
                (cid,),
            )
            sess_hi = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            conn.commit()
            hi_bundle = engine.ensure_slide_lesson(conn, sess_hi)
            self.assertIn("घातांक", hi_bundle["lesson"]["title"])

            # 8 & 9. Lesson version upgrade: existing sess1 stays on v1, new sess3 gets v2
            next_v = bump_master_lesson_version(conn, cid, "English")
            self.assertEqual(next_v, 2)
            s1_pinned = engine.ensure_slide_lesson(conn, sess1)
            self.assertEqual(s1_pinned["lesson"]["lesson_version"], 1)

            conn.execute(
                "INSERT INTO lesson_sessions (student_id, canonical_chapter_id, grade, subject, book, chapter, preferred_language, status) "
                "VALUES (1, ?, 'Grade 8', 'Maths', 'ICSE Maths', 'Exponents (Power)', 'English', 'in_progress')",
                (cid,),
            )
            sess3 = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            conn.commit()
            s3_new = engine.ensure_slide_lesson(conn, sess3)
            self.assertEqual(s3_new["lesson"]["lesson_version"], 2)

            # 6 & 7. Expired lease recovery + failed generation retry
            bump_master_lesson_version(conn, cid, "English")
            conn.execute(
                "INSERT INTO master_lessons (canonical_chapter_id, grade, subject, book, chapter_name, "
                "curriculum_version, lesson_version, lesson_order, language, status, is_active, lease_token, lease_expires_at, title) "
                "VALUES (?, 'Grade 8', 'Maths', 'ICSE Maths', 'Exponents (Power)', 1, 3, 0, 'English', 'generating', 1, 'stale-tok', datetime('now', '-5 minutes'), 'Stale')",
                (cid,),
            )
            conn.execute(
                "INSERT INTO lesson_sessions (student_id, canonical_chapter_id, grade, subject, book, chapter, preferred_language, status) "
                "VALUES (?, ?, 'Grade 8', 'Maths', 'ICSE Maths', 'Exponents (Power)', 'English', 'in_progress')",
                (s2_profile_id, cid),
            )
            sess4 = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            conn.commit()

            # First try fails -> status='failed', second try recovers and succeeds at v3
            llm_calls["fail_next"] = True
            with self.assertRaises(ProviderUnavailableError):
                engine.ensure_slide_lesson(conn, sess4)
            self.assertEqual(
                conn.execute("SELECT status FROM master_lessons WHERE lesson_version = 3").fetchone()["status"],
                "failed",
            )
            s4_ok = engine.ensure_slide_lesson(conn, sess4)
            self.assertEqual(s4_ok["lesson"]["lesson_version"], 3)

            # 10 & 11. Master Slide Visuals reuse + session-isolated personalized visuals
            master_slide_id = s4_ok["slides"][0]["id"]
            v_before = llm_calls["visual"]
            vis_s1 = generate_classroom_visuals(
                conn, gw, canonical_chapter_id=cid, grade="Grade 8", subject="Maths",
                book="ICSE Maths", chapter="Exponents (Power)", topic="Intro",
                master_slide_id=master_slide_id, session_id=sess1,
            )
            vis_s2 = generate_classroom_visuals(
                conn, gw, canonical_chapter_id=cid, grade="Grade 8", subject="Maths",
                book="ICSE Maths", chapter="Exponents (Power)", topic="Intro",
                master_slide_id=master_slide_id, session_id=sess2,
            )
            self.assertFalse(vis_s1["cached"])
            self.assertTrue(vis_s2["cached"])
            self.assertEqual(llm_calls["visual"], v_before + 1)

            # Personalized requests for sess1 and sess2 do NOT share cache
            p_vis1 = generate_classroom_visuals(
                conn, gw, canonical_chapter_id=cid, grade="Grade 8", subject="Maths",
                book="ICSE Maths", chapter="Exponents (Power)", topic="Intro",
                custom_request="explain simpler", session_id=sess1,
            )
            p_vis2 = generate_classroom_visuals(
                conn, gw, canonical_chapter_id=cid, grade="Grade 8", subject="Maths",
                book="ICSE Maths", chapter="Exponents (Power)", topic="Intro",
                custom_request="explain simpler", session_id=sess2,
            )
            self.assertFalse(p_vis1["cached"])
            self.assertFalse(p_vis2["cached"])
            self.assertTrue(p_vis1["is_personalized"])
            self.assertEqual(conn.execute("PRAGMA foreign_key_check;").fetchall(), [])
        finally:
            conn.close()
            srv.shutdown()

    def test_multilingual_voice_engine_and_caching(self):
        import base64
        from mimo_curriculum.voice_engine import (
            GoogleCloudTTSProvider,
            VoiceEngine,
            chunk_narration_text,
        )

        tts_calls = []
        fail_mode = {"fail": False}

        class TTSStubHandler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                req = json.loads(self.rfile.read(length).decode())
                if fail_mode["fail"]:
                    self.send_response(503)
                    self.end_headers()
                    self.wfile.write(b"tts unavailable")
                    return
                tts_calls.append(req)
                fake_mp3 = base64.b64encode(b"ID3FAKEAUDIO").decode("ascii")
                body = json.dumps({"audioContent": fake_mp3}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        srv = ThreadingHTTPServer(("127.0.0.1", 0), TTSStubHandler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()

        conn = get_connection(self.db_path)
        try:
            apply_migrations(conn)
            # Seed 2 sessions for personalized audio isolation test
            conn.execute("INSERT INTO grades (name, sort_order) VALUES ('Grade 8', 1)")
            gid = conn.execute("SELECT id FROM grades").fetchone()[0]
            conn.execute("INSERT INTO subjects (grade_id, name) VALUES (?, 'Maths')", (gid,))
            sid_s = conn.execute("SELECT id FROM subjects").fetchone()[0]
            conn.execute("INSERT INTO books (subject_id, name) VALUES (?, 'ICSE Maths')", (sid_s,))
            bid = conn.execute("SELECT id FROM books").fetchone()[0]
            conn.execute("INSERT INTO canonical_chapters (book_id, chapter_name) VALUES (?, 'Exponents')", (bid,))
            cid = conn.execute("SELECT id FROM canonical_chapters").fetchone()[0]
            conn.execute("INSERT INTO lesson_sessions (canonical_chapter_id, grade, subject, book, chapter) VALUES (?, 'Grade 8', 'Maths', 'ICSE Maths', 'Exponents')", (cid,))
            sess1 = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            conn.execute("INSERT INTO lesson_sessions (canonical_chapter_id, grade, subject, book, chapter) VALUES (?, 'Grade 8', 'Maths', 'ICSE Maths', 'Exponents')", (cid,))
            sess2 = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            conn.commit()

            prov = GoogleCloudTTSProvider(api_key="test-tts-key", endpoint=f"http://127.0.0.1:{port}/v1/text:synthesize")
            ve = VoiceEngine(providers=[prov])

            # 1. Hindi narration + chunk ordering + master cache reuse
            long_hi = "घातांक का अर्थ बार-बार गुणा करना है। जैसे 2 की घात 3 का मान 8 होता है। " * 5
            chunks = chunk_narration_text(long_hi, max_chars=120)
            self.assertGreater(len(chunks), 1)
            self.assertEqual([c["chunk_index"] for c in chunks], list(range(len(chunks))))

            r_hi = ve.synthesize(conn, text=long_hi, language="Hindi", lesson_version=1, is_personalized=False)
            self.assertEqual(r_hi["provider"], "google_cloud_tts")
            self.assertEqual(r_hi["bcp47"], "hi-IN")
            self.assertFalse(r_hi["cached"])
            self.assertTrue(len(r_hi["audio_base64"]) > 0)

            calls_after_first = len(tts_calls)
            r_hi_cached = ve.synthesize(conn, text=long_hi, language="Hindi", lesson_version=1, is_personalized=False)
            self.assertTrue(r_hi_cached["cached"])
            self.assertEqual(len(tts_calls), calls_after_first)

            # 2. English (India) narration
            r_en = ve.synthesize(conn, text="Two cubed equals eight.", language="English (India)")
            self.assertEqual(r_en["bcp47"], "en-IN")
            self.assertEqual(r_en["provider"], "google_cloud_tts")

            # 3. Hinglish code-switching
            r_hing = ve.synthesize(conn, text="2^3 ka matlab hai 2 × 2 × 2 = 8.", language="Hinglish")
            self.assertEqual(r_hing["language"], "Hinglish")
            self.assertEqual(r_hing["bcp47"], "hi-IN")

            # 4. Unsupported language never silently falls back to English
            r_unsup = ve.synthesize(conn, text="Hello", language="Klingon")
            self.assertTrue(r_unsup["unsupported_language"])
            self.assertFalse(r_unsup["fallback_to_browser"])
            self.assertEqual(r_unsup["audio_base64"], "")

            # 5. Provider failure falls back cleanly to browser_fallback
            fail_mode["fail"] = True
            r_fail = ve.synthesize(conn, text="Fallback test sentence.", language="Hindi")
            self.assertEqual(r_fail["provider"], "browser_fallback")
            self.assertTrue(r_fail["fallback_to_browser"])
            self.assertEqual(r_fail["bcp47"], "hi-IN")
            fail_mode["fail"] = False

            # 6. Personalized audio isolation across sessions
            p1 = ve.synthesize(conn, text="Personal tip for you.", language="English (India)", is_personalized=True, session_id=sess1)
            p2 = ve.synthesize(conn, text="Personal tip for you.", language="English (India)", is_personalized=True, session_id=sess2)
            self.assertFalse(p1["cached"])
            self.assertFalse(p2["cached"])
        finally:
            conn.close()
            srv.shutdown()

    def test_multi_student_auth_sessions_and_isolation(self):
        from mimo_curriculum.auth import (
            AuthError,
            assert_student_ownership,
            login_user,
            logout_token,
            register_user,
            resolve_auth_context,
        )
        from mimo_curriculum.streaks import record_qualifying_streak_activity

        conn = get_connection(self.db_path)
        try:
            apply_migrations(conn)

            # Seed chapter
            conn.execute("INSERT INTO grades (name, sort_order) VALUES ('Grade 8', 1)")
            gid = conn.execute("SELECT id FROM grades").fetchone()[0]
            conn.execute("INSERT INTO subjects (grade_id, name) VALUES (?, 'Maths')", (gid,))
            sid_s = conn.execute("SELECT id FROM subjects").fetchone()[0]
            conn.execute("INSERT INTO books (subject_id, name) VALUES (?, 'ICSE Maths')", (sid_s,))
            bid = conn.execute("SELECT id FROM books").fetchone()[0]
            conn.execute("INSERT INTO canonical_chapters (book_id, chapter_name) VALUES (?, 'Exponents')", (bid,))
            cid = conn.execute("SELECT id FROM canonical_chapters").fetchone()[0]
            conn.commit()

            # Register Student A and Student B
            reg_a = register_user(conn, email="a@mimo.edu", password="password123", name="Aarav", grade="Grade 8")
            reg_b = register_user(conn, email="b@mimo.edu", password="password456", name="Bina", grade="Grade 8")
            self.assertNotEqual(reg_a["user"]["id"], reg_b["user"]["id"])
            self.assertNotEqual(reg_a["profile"]["id"], reg_b["profile"]["id"])
            # Explicit user_id != student_id check (since default profile id=1 exists without user)
            self.assertNotEqual(reg_a["user"]["id"], reg_a["profile"]["id"])

            # Wrong password rejected
            with self.assertRaises(AuthError) as bad_ctx:
                login_user(conn, email="a@mimo.edu", password="wrongpassword")
            self.assertEqual(bad_ctx.exception.status, 401)

            # Valid login & resolve_auth_context
            log_a = login_user(conn, email="a@mimo.edu", password="password123")
            auth_a = resolve_auth_context(conn, {"Authorization": f"Bearer {log_a['token']}"}, require_auth=True)
            auth_b = resolve_auth_context(conn, {"Authorization": f"Bearer {reg_b['token']}"}, require_auth=True)
            self.assertEqual(auth_a.student_id, reg_a["profile"]["id"])
            self.assertEqual(auth_b.student_id, reg_b["profile"]["id"])

            # Cross-student ownership enforcement
            conn.execute(
                "INSERT INTO lesson_sessions (student_id, canonical_chapter_id, grade, subject, book, chapter) "
                "VALUES (?, ?, 'Grade 8', 'Maths', 'ICSE Maths', 'Exponents')",
                (auth_a.student_id, cid),
            )
            sess_a = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            conn.commit()

            assert_student_ownership(conn, auth_a, table="lesson_sessions", record_id=sess_a)
            with self.assertRaises(AuthError) as forb_ctx:
                assert_student_ownership(conn, auth_b, table="lesson_sessions", record_id=sess_a)
            self.assertEqual(forb_ctx.exception.status, 403)

            # Streak isolation per student
            record_qualifying_streak_activity(conn, "completed_lesson", reference_id=sess_a, student_id=auth_a.student_id)
            prof_a = conn.execute("SELECT current_streak FROM student_profiles WHERE id = ?", (auth_a.student_id,)).fetchone()
            prof_b = conn.execute("SELECT current_streak FROM student_profiles WHERE id = ?", (auth_b.student_id,)).fetchone()
            self.assertEqual(prof_a["current_streak"], 1)
            self.assertEqual(prof_b["current_streak"], 0)

            # Logout revokes session; expired session is rejected
            logout_token(conn, log_a["token"])
            with self.assertRaises(AuthError) as rev_ctx:
                resolve_auth_context(conn, {"Authorization": f"Bearer {log_a['token']}"}, require_auth=True)
            self.assertEqual(rev_ctx.exception.code, "session_revoked")

            conn.execute("UPDATE auth_sessions SET expires_at = datetime('now', '-1 hour') WHERE student_id = ?", (auth_b.student_id,))
            conn.commit()
            with self.assertRaises(AuthError) as exp_ctx:
                resolve_auth_context(conn, {"Authorization": f"Bearer {reg_b['token']}"}, require_auth=True)
            self.assertEqual(exp_ctx.exception.code, "session_expired")
            self.assertEqual(conn.execute("PRAGMA foreign_key_check;").fetchall(), [])
        finally:
            conn.close()

    def test_mimo2_chapter_journey_visual_selection_and_adaptive_quiz(self):
        from mimo_curriculum.auth import AuthError, assert_student_ownership, register_user
        from mimo_curriculum.chapter_engine import (
            ensure_chapter_journey,
            evaluate_journey_quiz,
            update_journey_stage,
        )
        from mimo_curriculum.llm_gateway import GatewayConfig, LLMGateway
        from mimo_curriculum.scene_generator import build_subject_scene_3d, select_teaching_medium

        # 1. Intelligent visual & 3D selection
        m_heart = select_teaching_medium("Biology", "Circulatory System", "Human Heart", "Chambers pump blood")
        self.assertTrue(m_heart["needs_3d"])
        self.assertEqual(m_heart["medium"], "3d_animation")
        s_heart = build_subject_scene_3d("Biology", "Circulatory System", "Human Heart")
        self.assertIsNotNone(s_heart)
        self.assertEqual(s_heart["scene_type"], "heart")
        self.assertGreaterEqual(s_heart["segment_duration_sec"], 10)

        m_solar = select_teaching_medium("Science", "Space", "Solar System", "Planets orbit the Sun")
        self.assertTrue(m_solar["needs_3d"])
        s_solar = build_subject_scene_3d("Science", "Space", "Solar System")
        self.assertIsNotNone(s_solar)
        self.assertEqual(s_solar["scene_type"], "solar_system")

        m_text = select_teaching_medium("English", "Grammar", "Nouns", "A noun names a person or place.")
        self.assertFalse(m_text["needs_3d"])
        self.assertIsNone(build_subject_scene_3d("English", "Grammar", "Nouns"))

        # Stub LLM for Chapter Journey generation
        journey_calls = {"count": 0}

        class JourneyStubHandler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                pass

            def do_GET(self):
                body = json.dumps({"data": [{"id": "free/journey-model:free"}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                journey_calls["count"] += 1
                length = int(self.headers.get("Content-Length", "0"))
                req = json.loads(self.rfile.read(length).decode())
                user_msg = req["messages"][-1]["content"]
                if "Evaluate kindly" in user_msg:
                    payload = {"is_correct": True, "feedback": "Spot on!"}
                else:
                    payload = {
                        "intro": {
                            "what_about": "Learn how the heart pumps blood.",
                            "why_learn": "Keeps every cell alive.",
                            "outcomes": ["Identify heart chambers"],
                            "real_world_connection": "Feel your pulse after running.",
                            "narration": "Welcome! Today we explore the human heart.",
                        },
                        "topics": [
                            {
                                "topic_order": 0,
                                "title": "Human Heart Chambers",
                                "opening_question": "Why does your heart beat faster when you run?",
                                "concepts": [
                                    {
                                        "title": "Four Chambers of the Heart",
                                        "explanation": "The heart has two atria and two ventricles.",
                                        "real_world_example": "Like a double pump in a building.",
                                        "diagram_nodes": ["Atria", "Ventricles", "Valves"],
                                        "understanding_check": {"prompt": "Name the upper chambers.", "expected_points": "atria"},
                                    }
                                ],
                                "quiz": [
                                    {
                                        "question_type": "mcq",
                                        "prompt": "How many chambers does a human heart have?",
                                        "options": ["2", "4", "6"],
                                        "correct_answer": "4",
                                        "explanation": "Two atria and two ventricles.",
                                        "difficulty": "medium",
                                    }
                                ],
                            }
                        ],
                        "revision": {
                            "summary": "The heart pumps blood through four chambers.",
                            "key_definitions": ["Atria: upper receiving chambers"],
                            "key_formulas": [],
                        },
                        "assessment": [
                            {
                                "topic_index": 0,
                                "question_type": "true_false",
                                "prompt": "The human heart has four chambers.",
                                "options": ["True", "False"],
                                "correct_answer": "True",
                                "explanation": "Two atria and two ventricles.",
                            }
                        ],
                    }
                body = json.dumps({"choices": [{"message": {"content": json.dumps(payload)}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        srv = ThreadingHTTPServer(("127.0.0.1", 0), JourneyStubHandler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()

        conn = get_connection(self.db_path)
        try:
            apply_migrations(conn)
            conn.execute("INSERT INTO grades (name, sort_order) VALUES ('Grade 7', 1)")
            gid = conn.execute("SELECT id FROM grades").fetchone()[0]
            conn.execute("INSERT INTO subjects (grade_id, name) VALUES (?, 'Biology')", (gid,))
            sid_s = conn.execute("SELECT id FROM subjects").fetchone()[0]
            conn.execute("INSERT INTO books (subject_id, name) VALUES (?, 'ICSE Bio')", (sid_s,))
            bid = conn.execute("SELECT id FROM books").fetchone()[0]
            conn.execute("INSERT INTO canonical_chapters (book_id, chapter_name) VALUES (?, 'Circulatory System')", (bid,))
            cid = conn.execute("SELECT id FROM canonical_chapters").fetchone()[0]
            conn.commit()

            reg_a = register_user(conn, email="j1@mimo.edu", password="password123", name="Jiya", grade="Grade 7")
            reg_b = register_user(conn, email="j2@mimo.edu", password="password456", name="Kabir", grade="Grade 7")
            stu_a = reg_a["profile"]["id"]
            stu_b = reg_b["profile"]["id"]

            conn.execute(
                "INSERT INTO lesson_sessions (student_id, canonical_chapter_id, grade, subject, book, chapter, preferred_language) "
                "VALUES (?, ?, 'Grade 7', 'Biology', 'ICSE Bio', 'Circulatory System', 'English')",
                (stu_a, cid),
            )
            sess_a = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            conn.execute(
                "INSERT INTO lesson_sessions (student_id, canonical_chapter_id, grade, subject, book, chapter, preferred_language) "
                "VALUES (?, ?, 'Grade 7', 'Biology', 'ICSE Bio', 'Circulatory System', 'English')",
                (stu_b, cid),
            )
            sess_b = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            conn.commit()

            gw = LLMGateway(GatewayConfig(base_url=f"http://127.0.0.1:{port}", api_key="k"))

            # 2. Journey generation, reuse & student isolation
            ja = ensure_chapter_journey(conn, gw, student_id=stu_a, session_id=sess_a)
            jb = ensure_chapter_journey(conn, gw, student_id=stu_b, session_id=sess_b)
            self.assertEqual(journey_calls["count"], 1)
            self.assertEqual(ja["journey"]["id"], jb["journey"]["id"])
            self.assertEqual(ja["journey"]["topics"][0]["concepts"][0]["scene_3d"]["scene_type"], "heart")

            # 3. Stage persistence
            p_upd = update_journey_stage(
                conn, student_id=stu_a, canonical_chapter_id=cid, stage="topic", topic_index=0, completed_topic_index=0
            )
            self.assertEqual(p_upd["current_stage"], "topic")
            self.assertIn(0, p_upd["completed_topics"])

            # 4. Mixed quizzes + adaptive mood + weak topics + final assessment streak
            wrong_ev = evaluate_journey_quiz(
                conn, gw, student_id=stu_a, session_id=sess_a, canonical_chapter_id=cid, topic_index=0,
                question=ja["journey"]["topics"][0]["quiz"][0], student_answer="2",
            )
            self.assertFalse(wrong_ev["is_correct"])
            self.assertEqual(wrong_ev["mascot_mood"], "encouraging")
            self.assertEqual(wrong_ev["next_difficulty"], "easy")
            self.assertIn(0, wrong_ev["weak_topics"])

            match_ev = evaluate_journey_quiz(
                conn, gw, student_id=stu_a, session_id=sess_a, canonical_chapter_id=cid, topic_index=0,
                question={"question_type": "match", "prompt": "Match", "pairs": {"Atria": "Upper"}, "explanation": "OK"},
                student_answer=json.dumps({"Atria": "Upper"}),
                is_final_assessment=True,
            )
            self.assertTrue(match_ev["is_correct"])
            self.assertEqual(match_ev["mascot_mood"], "celebrating")
            streak_a = conn.execute("SELECT current_streak FROM student_profiles WHERE id = ?", (stu_a,)).fetchone()["current_streak"]
            self.assertEqual(streak_a, 1)

            # 5. Cross-student ownership rejected
            with self.assertRaises(AuthError) as forb:
                from mimo_curriculum.auth import AuthContext
                assert_student_ownership(
                    conn, AuthContext(student_id=stu_b, user_id=reg_b["user"]["id"], email="j2@mimo.edu", role="student", authenticated=True),
                    table="lesson_sessions", record_id=sess_a,
                )
            self.assertEqual(forb.exception.status, 403)
            self.assertEqual(conn.execute("PRAGMA foreign_key_check;").fetchall(), [])
        finally:
            conn.close()
            srv.shutdown()

    def test_mithi_v2_flash_hindi_tts_caching_and_fallback(self):
        import base64
        import io
        import wave
        from mimo_curriculum.voice_engine import (
            GoogleCloudTTSProvider,
            MithiTTSProvider,
            VoiceEngine,
        )

        def make_wav_bytes(frames: int = 240) -> bytes:
            buf = io.BytesIO()
            with wave.open(buf, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(24000)
                w.writeframes(b"\x00\x00" * frames)
            return buf.getvalue()

        mithi_calls = []
        google_calls = []
        state = {"mithi_down": False}

        class MithiAndGoogleStubHandler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                req = json.loads(self.rfile.read(length).decode("utf-8"))
                if self.path == "/mithi/synthesize":
                    if self.headers.get("Authorization") != "Bearer test-mithi-tok":
                        self.send_response(401)
                        self.end_headers()
                        return
                    if state["mithi_down"]:
                        self.send_response(503)
                        self.end_headers()
                        self.wfile.write(b"space sleeping")
                        return
                    mithi_calls.append(req)
                    wav = make_wav_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "audio/wav")
                    self.send_header("Content-Length", str(len(wav)))
                    self.end_headers()
                    self.wfile.write(wav)
                    return

                if self.path.startswith("/google"):
                    google_calls.append(req)
                    fake_mp3 = base64.b64encode(b"ID3GOOGLE").decode("ascii")
                    body = json.dumps({"audioContent": fake_mp3}).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

        srv = ThreadingHTTPServer(("127.0.0.1", 0), MithiAndGoogleStubHandler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()

        conn = get_connection(self.db_path)
        try:
            apply_migrations(conn)
            mithi = MithiTTSProvider(endpoint=f"http://127.0.0.1:{port}/mithi", token="test-mithi-tok")
            google = GoogleCloudTTSProvider(api_key="g-key", endpoint=f"http://127.0.0.1:{port}/google")
            ve = VoiceEngine(providers=[mithi, google])

            # 1. Status reports Mithi configured
            status = ve.status_summary()
            self.assertTrue(status["mithi_configured"])
            self.assertEqual(status["active_providers"][0], "mithi_v2_flash")

            # 2. Hindi + Hinglish mixed long text prefers Mithi, chunks properly, returns valid merged WAV
            long_mixed = (
                "नमस्ते! आज हम Human Heart के बारे में सीखेंगे। "
                "दिल में 4 chambers होते हैं जो शरीर में blood pump करते हैं। " * 5
            )
            r1 = ve.synthesize(conn, text=long_mixed, language="Hindi", voice_id="vaidehi", lesson_version=1)
            self.assertEqual(r1["provider"], "mithi_v2_flash")
            self.assertEqual(r1["mime_type"], "audio/wav")
            self.assertFalse(r1["cached"])
            self.assertGreater(len(r1["chunks"]), 1)
            raw_wav = base64.b64decode(r1["audio_base64"])
            self.assertTrue(raw_wav.startswith(b"RIFF"))
            self.assertEqual(mithi_calls[0]["lang"], "hi")
            self.assertEqual(mithi_calls[0]["voice"], "vaidehi")
            self.assertEqual(len(google_calls), 0)

            # 3. Cache hit avoids calling Mithi again
            prev_calls = len(mithi_calls)
            r2 = ve.synthesize(conn, text=long_mixed, language="Hindi", voice_id="vaidehi", lesson_version=1)
            self.assertTrue(r2["cached"])
            self.assertEqual(len(mithi_calls), prev_calls)

            # 4. Mithi 503 automatically falls back to Google Cloud TTS
            state["mithi_down"] = True
            r_fb = ve.synthesize(conn, text="अध्याय का सारांश।", language="Hindi", voice_id="nakul", lesson_version=2)
            self.assertEqual(r_fb["provider"], "google_cloud_tts")
            self.assertEqual(len(google_calls), 1)

            # 5. Mithi 503 with no alternative cloud TTS -> honest browser_fallback
            ve_only_mithi = VoiceEngine(providers=[mithi])
            r_br = ve_only_mithi.synthesize(conn, text="अध्याय का सारांश।", language="Hindi", voice_id="vaidehi", lesson_version=3)
            self.assertEqual(r_br["provider"], "browser_fallback")
            self.assertTrue(r_br["fallback_to_browser"])
            self.assertEqual(r_br["audio_base64"], "")
        finally:
            conn.close()
            srv.shutdown()

    def test_hindi_response_quality_repetition_guard_and_context(self):
        from mimo_curriculum.language import check_and_clean_repetition
        from mimo_curriculum.llm_gateway import GatewayConfig, LLMGateway, _provider_label
        from mimo_curriculum.teaching_engine import TeachingEngine

        # 1. Provider label supports Groq and Sarvam uniformly
        self.assertEqual(_provider_label("https://api.groq.com/openai/v1"), "Groq")
        self.assertEqual(_provider_label("https://api.sarvam.ai/v1"), "Sarvam")

        # 2. Repetition guard strips meta-filler & duplicate sentences, preserves valid short emphasis
        noisy = (
            "ध्यान दो! "
            "मैंने तुम्हें कहा था कि मैं तुम्हें इस विषय के बारे में सहायता करूं। "
            "मैंने तुम्हें कहा था कि मैं तुम्हें इस विषय के बारे में सहायता करूं। "
            "प्रकाश संश्लेषण (Photosynthesis) वह प्रक्रिया है जिससे पौधे अपना भोजन बनाते हैं। "
            "प्रकाश संश्लेषण (Photosynthesis) वह प्रक्रिया है जिससे पौधे अपना भोजन बनाते हैं।"
        )
        cleaned, needs_retry, reason = check_and_clean_repetition(noisy)
        self.assertTrue(needs_retry)
        self.assertEqual(reason, "excessive_repetition")
        self.assertIn("ध्यान दो!", cleaned)
        self.assertNotIn("मैंने तुम्हें कहा था", cleaned)
        self.assertEqual(cleaned.count("अपना भोजन बनाते हैं"), 1)

        # 3. End-to-end TeachingEngine retry on repetition + conversation context + Hinglish prompt
        seen_requests = []
        call_idx = {"n": 0}

        class HindiQualityStubHandler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                pass

            def do_GET(self):
                body = json.dumps({"data": [{"id": "free/hindi-tutor:free"}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                req = json.loads(self.rfile.read(length).decode("utf-8"))
                seen_requests.append(req)
                call_idx["n"] += 1

                # First call simulates repetitive meta-filler -> guard must retry automatically
                if call_idx["n"] == 1:
                    text = (
                        "मैंने तुम्हें कहा था कि मैं तुम्हें इस विषय के बारे में सहायता करूं। "
                        "मैंने तुम्हें कहा था कि मैं तुम्हें इस विषय के बारे में सहायता करूं।"
                    )
                else:
                    text = (
                        "चलो, इसे एक आसान उदाहरण से समझते हैं। "
                        "घातांक (Exponent) बताता है कि किसी संख्या को खुद से कितनी बार गुणा करना है, जैसे 2^3 का मतलब 2 × 2 × 2 = 8 है।"
                    )
                body = json.dumps({"choices": [{"message": {"content": text}}]}, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        srv = ThreadingHTTPServer(("127.0.0.1", 0), HindiQualityStubHandler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()

        conn = get_connection(self.db_path)
        try:
            apply_migrations(conn)
            conn.execute("INSERT INTO chat_conversations (title, grade, subject, preferred_language) VALUES ('Maths Doubt', 'Grade 8', 'Maths', 'Hindi')")
            conv_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            conn.execute(
                "INSERT INTO chat_messages (conversation_id, role, content) VALUES (?, 'student', 'मुझे घातांक समझ नहीं आया')",
                (conv_id,),
            )
            conn.commit()

            gw = LLMGateway(GatewayConfig(base_url=f"http://127.0.0.1:{port}", api_key="k"))
            engine = TeachingEngine(gw)

            res = engine.answer_tutor_question(
                conn,
                question="Exponents ko simple example se samjhao",
                grade="Grade 8",
                subject="Maths",
                conversation_id=conv_id,
            )
            self.assertEqual(res["preferred_language"], "Hindi")
            self.assertIn("घातांक (Exponent)", res["reply"])
            self.assertNotIn("मैंने तुम्हें कहा था", res["reply"])
            # First attempt was rejected for meta-filler, second succeeded -> 2 POST calls
            self.assertEqual(len(seen_requests), 2)
            # Conversation history was included in messages
            roles_sent = [m["role"] for m in seen_requests[1]["messages"]]
            self.assertIn("user", roles_sent)
            self.assertTrue(any("मुझे घातांक समझ नहीं आया" in m["content"] for m in seen_requests[1]["messages"]))
        finally:
            conn.close()
            srv.shutdown()


if __name__ == "__main__":
    unittest.main()
