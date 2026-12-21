"""HTTP API server exposing Mimo's curriculum, session, and tutor endpoints."""

import json
import os
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from mimo_curriculum.api import (
    get_chapter_resources,
    get_chapter_teaching_outline,
    get_grade_subjects_and_books,
    list_chapters,
    retrieve_knowledge_for_question,
)
from mimo_curriculum.auth import (
    AUTH_RATE_LIMITER,
    VOICE_RATE_LIMITER,
    AuthError,
    assert_student_ownership,
    extract_session_token,
    login_user,
    logout_token,
    register_user,
    resolve_auth_context,
)
from mimo_curriculum.chapter_engine import (
    ensure_chapter_journey,
    evaluate_journey_quiz,
    update_journey_stage,
)
from mimo_curriculum.db import apply_migrations, get_connection
from mimo_curriculum.lesson_planner import bump_master_lesson_version
from mimo_curriculum.llm_gateway import LLMGateway, ProviderUnavailableError
from mimo_curriculum.pipeline import DEFAULT_DB
from mimo_curriculum.streaks import record_qualifying_streak_activity, refresh_profile_streaks
from mimo_curriculum.teaching_engine import TeachingEngine
from mimo_curriculum.visual_planner import generate_classroom_visuals
from mimo_curriculum.voice_engine import OpenAICompatibleSTTProvider, VoiceEngine

GATEWAY = LLMGateway()
ENGINE = TeachingEngine(GATEWAY)
VOICE_ENGINE = VoiceEngine()
STT_PROVIDER = OpenAICompatibleSTTProvider()

HOST = "127.0.0.1"
PORT = 8000
ALLOWED_UPLOAD_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".pdf"}
MAX_UPLOAD_BYTES = 10 * 1024 * 1024


def _dict_rows(rows: list[sqlite3.Row]) -> list[dict]:
    return [dict(r) for r in rows]


class MimoHandler(BaseHTTPRequestHandler):
    db_path = DEFAULT_DB

    def log_message(self, format, *args):
        # Keep server output clean
        pass

    def _allowed_origin(self) -> str:
        req_origin = self.headers.get("Origin") or ""
        env_origins = {
            o.strip()
            for o in (os.environ.get("MIMO_CORS_ORIGINS") or "http://localhost:5173,http://127.0.0.1:5173").split(",")
            if o.strip()
        }
        if req_origin in env_origins:
            return req_origin
        return next(iter(env_origins), "http://localhost:5173")

    def _client_key(self) -> str:
        return self.client_address[0] if self.client_address else "local"

    def _send_json(self, status: int, payload: object, extra_headers: dict[str, str] | None = None) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", self._allowed_origin())
        self.send_header("Access-Control-Allow-Credentials", "true")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PATCH, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-Admin-Token")
        if extra_headers:
            for hk, hv in extra_headers.items():
                self.send_header(hk, hv)
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        return json.loads(raw) if raw.strip() else {}

    def do_OPTIONS(self):
        self._send_json(204, {})

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = {k: v[0] for k, v in parse_qs(parsed.query).items()}

        conn = get_connection(self.db_path)
        try:
            if path == "/api/health":
                chap_cnt = conn.execute("SELECT COUNT(*) FROM canonical_chapters").fetchone()[0]
                res_cnt = conn.execute("SELECT COUNT(*) FROM resources").fetchone()[0]
                ek_cnt = conn.execute("SELECT COUNT(*) FROM extracted_knowledge").fetchone()[0]
                return self._send_json(200, {
                    "ok": True,
                    "canonical_chapters": chap_cnt,
                    "resources": res_cnt,
                    "student_visible_resources": conn.execute(
                        "SELECT COUNT(*) FROM resources WHERE student_visible = 1"
                    ).fetchone()[0],
                    "extracted_knowledge": ek_cnt,
                    "curriculum_content_extracted": ek_cnt > 0,
                })

            if path == "/api/llm/status":
                GATEWAY.reload_env_if_needed()
                if GATEWAY.config.url_error:
                    return self._send_json(200, {
                        **GATEWAY.status_summary(),
                        "available": False,
                        "code": "invalid_base_url",
                        "error": GATEWAY.config.url_error,
                    })
                if not GATEWAY.is_configured:
                    return self._send_json(200, {
                        **GATEWAY.status_summary(),
                        "available": False,
                        "code": "provider_not_configured",
                        "error": "No LLM gateway configured on the backend (set MIMO_LLM_BASE_URL in .env).",
                    })
                try:
                    summary = GATEWAY.discover_models()
                    return self._send_json(200, {**summary, "available": True, "error": None})
                except ProviderUnavailableError as exc:
                    return self._send_json(200, {
                        **GATEWAY.status_summary(),
                        "available": False,
                        "code": exc.code,
                        "error": exc.message,
                    })

            if path == "/api/tts/status":
                return self._send_json(200, {
                    "active_provider": "browser_speech_synthesis",
                    "providers": {
                        "browser_speech_synthesis": {
                            "available_in_browser": True,
                            "supports_pause_resume": True,
                            "supports_sentence_highlighting": True,
                            "languages": ["en", "hi"],
                        },
                        "piper_tts": {
                            "available": False,
                            "installed": False,
                            "upstream_repo": "https://github.com/OHF-Voice/piper1-gpl",
                            "engine_license": "GPL-3.0-or-later",
                            "voice_models_repo": "rhasspy/piper-voices",
                            "note": "Piper binary and ONNX voice models are not installed locally; using browser SpeechSynthesis.",
                        },
                    },
                })

            if path == "/api/classroom/slides":
                sid = qs.get("session_id")
                if not sid or not sid.isdigit():
                    return self._send_json(400, {"error": "Missing or invalid session_id"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                    return self._send_json(200, ENGINE.get_slide_classroom_state(conn, int(sid)))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                except Exception as exc:
                    return self._send_json(404, {"error": str(exc)})

            if path == "/api/classroom/state":
                sid = qs.get("session_id")
                if not sid or not sid.isdigit():
                    return self._send_json(400, {"error": "Missing or invalid session_id"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                    return self._send_json(200, ENGINE.get_classroom_state(conn, int(sid)))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                except Exception as exc:
                    return self._send_json(404, {"error": str(exc)})

            if path == "/api/chapter-journey":
                sid = qs.get("session_id")
                if not sid or not sid.isdigit():
                    return self._send_json(400, {"error": "Missing or invalid session_id"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    sess_row = assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                    chap_id = int(sess_row["canonical_chapter_id"])
                    lang = sess_row["preferred_language"] or "English"
                    existing = conn.execute(
                        "SELECT * FROM chapter_journeys WHERE canonical_chapter_id = ? "
                        "AND language = ? AND is_active = 1 AND status = 'ready' "
                        "ORDER BY journey_version DESC LIMIT 1",
                        (chap_id, lang),
                    ).fetchone()
                    if not existing:
                        return self._send_json(200, {"journey": None, "progress": None})
                    prog_row = conn.execute(
                        "SELECT * FROM student_chapter_progress WHERE student_id = ? AND canonical_chapter_id = ?",
                        (auth.student_id, chap_id),
                    ).fetchone()
                    prog = None
                    if prog_row:
                        prog = dict(prog_row)
                        prog["completed_topics"] = json.loads(prog.pop("completed_topics_json", "[]"))
                        prog["topic_scores"] = json.loads(prog.pop("topic_scores_json", "{}"))
                        prog["weak_topics"] = json.loads(prog.pop("weak_topics_json", "[]"))
                    return self._send_json(200, {
                        "journey": {
                            "id": existing["id"],
                            "canonical_chapter_id": chap_id,
                            "curriculum_version": existing["curriculum_version"],
                            "journey_version": existing["journey_version"],
                            "language": existing["language"],
                            "model_used": existing["model_used"],
                            "intro": json.loads(existing["intro_json"]),
                            "topics": json.loads(existing["topics_json"]),
                            "revision": json.loads(existing["revision_json"]),
                            "assessment": json.loads(existing["assessment_json"]),
                        },
                        "progress": prog,
                    })
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})

            if path == "/api/current-affairs":
                grade = qs.get("grade")
                sql = "SELECT * FROM current_affairs WHERE student_visible = 1"
                params = []
                if grade:
                    sql += " AND grade = ?"
                    params.append(grade)
                sql += " ORDER BY grade ASC, id ASC"
                return self._send_json(200, {"current_affairs": _dict_rows(conn.execute(sql, params).fetchall())})

            if path == "/api/master-lessons/status":
                lesson_counts = {
                    r["status"]: r["cnt"]
                    for r in conn.execute("SELECT status, COUNT(*) AS cnt FROM master_lessons GROUP BY status").fetchall()
                }
                visual_counts = {
                    r["status"]: r["cnt"]
                    for r in conn.execute("SELECT status, COUNT(*) AS cnt FROM master_slide_visuals GROUP BY status").fetchall()
                }
                return self._send_json(200, {"master_lessons": lesson_counts, "master_slide_visuals": visual_counts})

            if path == "/api/grades":
                rows = conn.execute(
                    "SELECT g.id, g.name, g.sort_order, "
                    "COUNT(DISTINCT s.id) AS subject_count, "
                    "COUNT(DISTINCT c.id) AS chapter_count "
                    "FROM grades g "
                    "LEFT JOIN subjects s ON s.grade_id = g.id "
                    "LEFT JOIN books b ON b.subject_id = s.id "
                    "LEFT JOIN canonical_chapters c ON c.book_id = b.id "
                    "GROUP BY g.id ORDER BY g.sort_order ASC"
                ).fetchall()
                return self._send_json(200, {"grades": _dict_rows(rows)})

            if path == "/api/subjects":
                grade = qs.get("grade")
                if not grade:
                    return self._send_json(400, {"error": "Missing grade parameter"})
                subjects = get_grade_subjects_and_books(conn, grade)
                return self._send_json(200, {"grade": grade, "subjects": subjects})

            if path == "/api/chapters":
                grade = qs.get("grade")
                subject = qs.get("subject")
                book = qs.get("book")
                search = (qs.get("q") or "").strip().lower()
                if not grade or not subject:
                    return self._send_json(400, {"error": "Missing grade or subject parameter"})
                chapters = list_chapters(conn, grade, subject, book=book)
                if search:
                    chapters = [
                        c for c in chapters
                        if search in c["chapter_name"].lower()
                        or search in c["book"].lower()
                        or search in str(c["chapter_number"]).lower()
                    ]
                # Attach real session progress for THIS student only
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    sess_rows = conn.execute(
                        "SELECT canonical_chapter_id, status, progress_percent "
                        "FROM lesson_sessions WHERE student_id = ? AND grade = ? AND subject = ? "
                        "ORDER BY updated_at DESC",
                        (auth.student_id, grade, subject),
                    ).fetchall()
                except AuthError:
                    sess_rows = []
                sess_map = {}
                for sr in sess_rows:
                    cid = sr["canonical_chapter_id"]
                    if cid not in sess_map:
                        sess_map[cid] = {"status": sr["status"], "progress_percent": sr["progress_percent"]}
                for ch in chapters:
                    st = sess_map.get(ch["canonical_chapter_id"])
                    ch["session_status"] = st["status"] if st else "not_started"
                    ch["progress_percent"] = st["progress_percent"] if st else 0
                return self._send_json(200, {"grade": grade, "subject": subject, "chapters": chapters})

            if path == "/api/chapter-detail":
                grade = qs.get("grade")
                subject = qs.get("subject")
                book = qs.get("book")
                chapter = qs.get("chapter")
                chap_num = qs.get("chapter_number")
                if not all([grade, subject, book, chapter]):
                    return self._send_json(400, {"error": "Missing grade, subject, book, or chapter"})
                resources = get_chapter_resources(conn, grade, subject, book, chapter, chapter_number=chap_num)
                outline = get_chapter_teaching_outline(conn, grade, subject, book, chapter, chapter_number=chap_num)
                if not outline:
                    return self._send_json(404, {"error": "Chapter not found"})
                return self._send_json(200, {"outline": outline, "resources": resources})

            if path == "/api/auth/me":
                try:
                    auth = resolve_auth_context(conn, self.headers)
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                prof = conn.execute("SELECT * FROM student_profiles WHERE id = ?", (auth.student_id,)).fetchone()
                return self._send_json(200, {
                    "authenticated": auth.authenticated,
                    "user_id": auth.user_id,
                    "student_id": auth.student_id,
                    "email": auth.email,
                    "role": auth.role,
                    "profile": dict(prof) if prof else None,
                })

            if path == "/api/voice/status":
                st = VOICE_ENGINE.status_summary()
                st["stt_configured"] = STT_PROVIDER.is_configured()
                st["stt_provider"] = STT_PROVIDER.name if STT_PROVIDER.is_configured() else "browser_speech_recognition"
                return self._send_json(200, st)

            if path == "/api/profile":
                try:
                    auth = resolve_auth_context(conn, self.headers)
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                row = conn.execute("SELECT * FROM student_profiles WHERE id = ?", (auth.student_id,)).fetchone()
                return self._send_json(200, {"profile": dict(row) if row else None})

            if path == "/api/sessions":
                try:
                    auth = resolve_auth_context(conn, self.headers)
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                rows = conn.execute(
                    "SELECT * FROM lesson_sessions WHERE student_id = ? ORDER BY updated_at DESC LIMIT 100",
                    (auth.student_id,),
                ).fetchall()
                return self._send_json(200, {"sessions": _dict_rows(rows)})

            if path == "/api/learning-summary":
                try:
                    auth = resolve_auth_context(conn, self.headers)
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                streak_info = refresh_profile_streaks(conn, student_id=auth.student_id)
                profile_row = conn.execute("SELECT * FROM student_profiles WHERE id = ?", (auth.student_id,)).fetchone()
                profile = dict(profile_row) if profile_row else None
                sessions = _dict_rows(
                    conn.execute(
                        "SELECT * FROM lesson_sessions WHERE student_id = ? ORDER BY updated_at DESC",
                        (auth.student_id,),
                    ).fetchall()
                )
                completed = [s for s in sessions if s["status"] == "completed"]
                in_prog = [s for s in sessions if s["status"] in ("in_progress", "paused")]
                saved_qs = _dict_rows(
                    conn.execute(
                        "SELECT * FROM saved_questions WHERE student_id = ? ORDER BY created_at DESC LIMIT 50",
                        (auth.student_id,),
                    ).fetchall()
                )
                return self._send_json(200, {
                    "profile": profile,
                    "authenticated": auth.authenticated,
                    "email": auth.email,
                    "streak_days": streak_info["current_streak"],
                    "best_streak": streak_info["best_streak"],
                    "completed_count": len(completed),
                    "in_progress_count": len(in_prog),
                    "latest_session": sessions[0] if sessions else None,
                    "sessions": sessions,
                    "saved_questions": saved_qs,
                })

            if path == "/api/conversations":
                try:
                    auth = resolve_auth_context(conn, self.headers)
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                convs = _dict_rows(
                    conn.execute(
                        "SELECT * FROM chat_conversations WHERE student_id = ? ORDER BY updated_at DESC",
                        (auth.student_id,),
                    ).fetchall()
                )
                return self._send_json(200, {"conversations": convs})

            if path.startswith("/api/conversations/"):
                try:
                    auth = resolve_auth_context(conn, self.headers)
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                conv_id = path.split("/")[-1]
                if not conv_id.isdigit():
                    return self._send_json(400, {"error": "Invalid conversation id"})
                try:
                    assert_student_ownership(conn, auth, table="chat_conversations", record_id=int(conv_id))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                msgs = _dict_rows(
                    conn.execute(
                        "SELECT * FROM chat_messages WHERE conversation_id = ? ORDER BY id ASC",
                        (int(conv_id),),
                    ).fetchall()
                )
                for m in msgs:
                    m["sources"] = json.loads(m.pop("sources_json", "[]"))
                return self._send_json(200, {"messages": msgs})

            if path == "/api/search":
                q = (qs.get("q") or "").strip()
                grade = qs.get("grade")
                if not q:
                    return self._send_json(200, {"results": []})
                sql = (
                    "SELECT g.name AS grade, s.name AS subject, b.name AS book, "
                    "c.chapter_name AS chapter, c.chapter_number "
                    "FROM canonical_chapters c "
                    "JOIN books b ON b.id = c.book_id "
                    "JOIN subjects s ON s.id = b.subject_id "
                    "JOIN grades g ON g.id = s.grade_id "
                    "WHERE (c.chapter_name LIKE ? OR b.name LIKE ? OR s.name LIKE ?)"
                )
                params: list = [f"%{q}%", f"%{q}%", f"%{q}%"]
                if grade:
                    sql += " AND g.name = ?"
                    params.append(grade)
                sql += " LIMIT 30"
                rows = _dict_rows(conn.execute(sql, params).fetchall())
                return self._send_json(200, {"results": rows})

            if path == "/api/classroom/slides/generate":
                sid = body.get("session_id")
                if not sid:
                    return self._send_json(400, {"error": "Missing session_id"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                    return self._send_json(200, ENGINE.ensure_slide_lesson(conn, int(sid)))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                except ProviderUnavailableError as exc:
                    return self._send_json(503, {"error": exc.message, "code": exc.code, "retryable": exc.retryable})

            if path == "/api/classroom/slides/advance":
                sid = body.get("session_id")
                idx = body.get("slide_index")
                if sid is None or idx is None:
                    return self._send_json(400, {"error": "Missing session_id or slide_index"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                return self._send_json(200, ENGINE.advance_slide(
                    conn,
                    int(sid),
                    int(idx),
                    mark_completed_slide_id=body.get("mark_completed_slide_id"),
                    narration_enabled=body.get("narration_enabled"),
                ))

            if path == "/api/classroom/slides/answer":
                sid = body.get("session_id")
                slide_id = body.get("slide_id")
                ans = (body.get("answer") or "").strip()
                if not sid or not slide_id or not ans:
                    return self._send_json(400, {"error": "Missing session_id, slide_id, or answer"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                    return self._send_json(200, ENGINE.evaluate_slide_answer(conn, int(sid), int(slide_id), ans))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                except ProviderUnavailableError as exc:
                    return self._send_json(503, {"error": exc.message, "code": exc.code, "retryable": exc.retryable})

            if path == "/api/classroom/slides/hint":
                sid = body.get("session_id")
                slide_id = body.get("slide_id")
                if not sid or not slide_id:
                    return self._send_json(400, {"error": "Missing session_id or slide_id"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                return self._send_json(200, ENGINE.request_slide_hint(conn, int(sid), int(slide_id)))

            if path == "/api/classroom/visuals":
                sid = body.get("session_id")
                canonical_chapter_id = body.get("canonical_chapter_id")
                grade = body.get("grade") or ""
                subject = body.get("subject") or ""
                book = body.get("book") or ""
                chapter = body.get("chapter") or ""
                language = body.get("language") or ""

                if sid is not None:
                    try:
                        auth = resolve_auth_context(conn, self.headers)
                        assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                    except AuthError as exc:
                        return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                    sess_row = conn.execute(
                        "SELECT ls.canonical_chapter_id, g.name AS grade, s.name AS subject, "
                        "b.name AS book, c.chapter_name AS chapter, "
                        "COALESCE(ls.preferred_language, 'English') AS preferred_language "
                        "FROM lesson_sessions ls "
                        "JOIN canonical_chapters c ON c.id = ls.canonical_chapter_id "
                        "JOIN books b ON b.id = c.book_id "
                        "JOIN subjects s ON s.id = b.subject_id "
                        "JOIN grades g ON g.id = s.grade_id "
                        "WHERE ls.id = ?",
                        (int(sid),),
                    ).fetchone()
                    if not sess_row:
                        return self._send_json(404, {"error": "Session not found"})
                    canonical_chapter_id = sess_row["canonical_chapter_id"]
                    grade = grade or sess_row["grade"]
                    subject = subject or sess_row["subject"]
                    book = book or sess_row["book"]
                    chapter = chapter or sess_row["chapter"]
                    language = language or sess_row["preferred_language"]

                if not all([grade, subject, book, chapter]):
                    return self._send_json(400, {"error": "Missing session_id or grade/subject/book/chapter"})

                lang_norm = "Hindi" if str(language).lower() in ("hi", "hindi") else ("English" if str(language).lower() in ("en", "english", "") else str(language))
                custom_req = body.get("custom_request") or ""
                admin_token = os.environ.get("MIMO_ADMIN_TOKEN", "")
                req_admin = self.headers.get("X-Admin-Token", "")
                is_admin = bool(admin_token and req_admin == admin_token)
                allow_refresh = bool(body.get("force_refresh", False)) and (bool(custom_req.strip()) or is_admin)
                master_slide_id = body.get("slide_id") or body.get("master_slide_id")

                try:
                    result = generate_classroom_visuals(
                        conn,
                        GATEWAY,
                        canonical_chapter_id=int(canonical_chapter_id) if canonical_chapter_id else None,
                        grade=grade,
                        subject=subject,
                        book=book,
                        chapter=chapter,
                        topic=body.get("topic") or chapter,
                        objective=body.get("objective") or f"Understand {chapter}",
                        explanation=body.get("explanation") or "",
                        language=lang_norm,
                        custom_request=custom_req,
                        force_refresh=allow_refresh,
                        master_slide_id=int(master_slide_id) if master_slide_id else None,
                        session_id=int(sid) if sid is not None else None,
                    )
                    return self._send_json(200, result)
                except ProviderUnavailableError as exc:
                    return self._send_json(503, {"error": exc.message, "code": exc.code, "retryable": exc.retryable})

            if path == "/api/chapter-journey/generate":
                sid = body.get("session_id")
                if not sid:
                    return self._send_json(400, {"error": "Missing session_id"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                    return self._send_json(200, ensure_chapter_journey(conn, GATEWAY, student_id=auth.student_id, session_id=int(sid)))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                except ProviderUnavailableError as exc:
                    return self._send_json(503, {"error": exc.message, "code": exc.code, "retryable": exc.retryable})

            if path == "/api/chapter-journey/stage":
                sid = body.get("session_id")
                stage = body.get("stage")
                if not sid or not stage:
                    return self._send_json(400, {"error": "Missing session_id or stage"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    sess_row = assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                    prog = update_journey_stage(
                        conn,
                        student_id=auth.student_id,
                        canonical_chapter_id=int(sess_row["canonical_chapter_id"]),
                        stage=str(stage),
                        topic_index=int(body.get("topic_index") or 0),
                        completed_topic_index=body.get("completed_topic_index"),
                    )
                    return self._send_json(200, {"progress": prog})
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                except ValueError as exc:
                    return self._send_json(400, {"error": str(exc)})

            if path == "/api/chapter-journey/quiz":
                sid = body.get("session_id")
                question = body.get("question")
                ans = (body.get("answer") or "").strip()
                if not sid or not isinstance(question, dict) or not ans:
                    return self._send_json(400, {"error": "Missing session_id, question, or answer"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    sess_row = assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                    res = evaluate_journey_quiz(
                        conn,
                        GATEWAY,
                        student_id=auth.student_id,
                        session_id=int(sid),
                        canonical_chapter_id=int(sess_row["canonical_chapter_id"]),
                        topic_index=int(body.get("topic_index") or 0),
                        question=question,
                        student_answer=ans,
                        difficulty=str(body.get("difficulty") or "medium"),
                        is_final_assessment=bool(body.get("is_final_assessment", False)),
                    )
                    return self._send_json(200, res)
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})

            if path == "/api/master-lessons/regenerate":
                admin_token = os.environ.get("MIMO_ADMIN_TOKEN", "")
                req_admin = self.headers.get("X-Admin-Token", "")
                if not admin_token or req_admin != admin_token:
                    return self._send_json(403, {"error": "Admin authorization required"})
                cid = body.get("canonical_chapter_id")
                if not cid:
                    return self._send_json(400, {"error": "Missing canonical_chapter_id"})
                lang = body.get("language") or "English"
                next_v = bump_master_lesson_version(conn, int(cid), language=lang)
                return self._send_json(200, {"ok": True, "canonical_chapter_id": int(cid), "language": lang, "next_lesson_version": next_v})

            if path == "/api/classroom/outline":
                sid = body.get("session_id")
                if not sid:
                    return self._send_json(400, {"error": "Missing session_id"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                    return self._send_json(200, ENGINE.ensure_chapter_outline(conn, int(sid)))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                except ProviderUnavailableError as exc:
                    return self._send_json(503, {"error": exc.message, "code": exc.code, "retryable": exc.retryable})

            if path == "/api/classroom/answer":
                sid = body.get("session_id")
                cid = body.get("concept_id")
                ans = (body.get("answer") or "").strip()
                if not sid or not cid or not ans:
                    return self._send_json(400, {"error": "Missing session_id, concept_id, or answer"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                    return self._send_json(200, ENGINE.evaluate_student_answer(conn, int(sid), int(cid), ans))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                except ProviderUnavailableError as exc:
                    return self._send_json(503, {"error": exc.message, "code": exc.code, "retryable": exc.retryable})

            if path == "/api/classroom/hint":
                sid = body.get("session_id")
                cid = body.get("concept_id")
                if not sid or not cid:
                    return self._send_json(400, {"error": "Missing session_id or concept_id"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                return self._send_json(200, ENGINE.request_hint(conn, int(sid), int(cid)))

            if path == "/api/classroom/simpler":
                sid = body.get("session_id")
                cid = body.get("concept_id")
                if not sid or not cid:
                    return self._send_json(400, {"error": "Missing session_id or concept_id"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                return self._send_json(200, ENGINE.request_simpler_explanation(conn, int(sid), int(cid)))

            if path == "/api/classroom/complete":
                sid = body.get("session_id")
                if not sid:
                    return self._send_json(400, {"error": "Missing session_id"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                return self._send_json(200, ENGINE.complete_lesson(conn, int(sid)))

            if path == "/api/knowledge-check":
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    if body.get("session_id") is not None:
                        assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(body["session_id"]))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                streak_info = record_qualifying_streak_activity(
                    conn, "knowledge_check", reference_id=body.get("session_id"), student_id=auth.student_id
                )
                return self._send_json(200, {"ok": True, **streak_info})

            return self._send_json(404, {"error": f"Unknown endpoint: {path}"})
        finally:
            conn.close()

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            body = self._read_json()
        except Exception:
            return self._send_json(400, {"error": "Invalid JSON body"})

        conn = get_connection(self.db_path)
        try:
            if path == "/api/auth/register":
                ok, retry_after = AUTH_RATE_LIMITER.check(f"reg:{self._client_key()}")
                if not ok:
                    return self._send_json(429, {"error": "Too many registration attempts. Please wait."}, {"Retry-After": str(retry_after)})
                try:
                    res = register_user(
                        conn,
                        email=body.get("email") or "",
                        password=body.get("password") or "",
                        name=body.get("name") or "",
                        grade=body.get("grade") or "Grade 5",
                        preferred_language=body.get("preferred_language") or "English (India)",
                    )
                    cookie = f"mimo_session={res['token']}; HttpOnly; SameSite=Lax; Path=/"
                    return self._send_json(201, res, {"Set-Cookie": cookie})
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})

            if path == "/api/auth/login":
                ok, retry_after = AUTH_RATE_LIMITER.check(f"login:{self._client_key()}")
                if not ok:
                    return self._send_json(429, {"error": "Too many login attempts. Please wait."}, {"Retry-After": str(retry_after)})
                try:
                    res = login_user(conn, email=body.get("email") or "", password=body.get("password") or "")
                    cookie = f"mimo_session={res['token']}; HttpOnly; SameSite=Lax; Path=/"
                    return self._send_json(200, res, {"Set-Cookie": cookie})
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})

            if path == "/api/auth/logout":
                tok = extract_session_token(self.headers)
                logout_token(conn, tok)
                return self._send_json(200, {"ok": True}, {"Set-Cookie": "mimo_session=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0"})

            if path == "/api/voice/synthesize":
                ok, retry_after = VOICE_RATE_LIMITER.check(f"tts:{self._client_key()}")
                if not ok:
                    return self._send_json(429, {"error": "Voice synthesis rate limit reached."}, {"Retry-After": str(retry_after)})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    sid = body.get("session_id")
                    if sid is not None:
                        assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                text = (body.get("text") or "").strip()
                if not text or len(text) > 4000:
                    return self._send_json(400, {"error": "Text must be between 1 and 4000 characters."})
                res = VOICE_ENGINE.synthesize(
                    conn,
                    text=text,
                    language=body.get("language") or "English (India)",
                    voice_id=body.get("voice_id") or "",
                    rate=float(body.get("rate") or 1.0),
                    lesson_version=int(body.get("lesson_version") or 1),
                    is_personalized=bool(body.get("is_personalized", False)),
                    session_id=int(body["session_id"]) if body.get("session_id") is not None else None,
                )
                return self._send_json(200, res)

            if path == "/api/voice/transcribe":
                ok, retry_after = VOICE_RATE_LIMITER.check(f"stt:{self._client_key()}")
                if not ok:
                    return self._send_json(429, {"error": "Speech transcription rate limit reached."}, {"Retry-After": str(retry_after)})
                try:
                    resolve_auth_context(conn, self.headers)
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                if not STT_PROVIDER.is_configured():
                    return self._send_json(501, {"error": "Server STT provider is not configured; use browser SpeechRecognition.", "code": "stt_unconfigured"})
                import base64 as _b64
                b64_audio = body.get("audio_base64") or ""
                if not b64_audio:
                    return self._send_json(400, {"error": "Missing audio_base64"})
                try:
                    raw_audio = _b64.b64decode(b64_audio)
                except Exception:
                    return self._send_json(400, {"error": "Invalid audio_base64 payload"})
                if len(raw_audio) > 5 * 1024 * 1024:
                    return self._send_json(400, {"error": "Audio exceeds 5 MB limit"})
                try:
                    return self._send_json(200, STT_PROVIDER.transcribe(
                        raw_audio,
                        filename=str(body.get("filename") or "speech.webm"),
                        language=str(body.get("language") or "English (India)"),
                    ))
                except Exception as exc:
                    return self._send_json(502, {"error": f"STT provider error: {type(exc).__name__}"})

            if path == "/api/sessions":
                try:
                    auth = resolve_auth_context(conn, self.headers)
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                if body.get("student_id") is not None and int(body["student_id"]) != auth.student_id:
                    return self._send_json(403, {"error": "Cannot create sessions for another student"})

                grade = body.get("grade")
                subject = body.get("subject")
                book = body.get("book")
                chapter = body.get("chapter")
                chap_num = body.get("chapter_number")
                mode = body.get("mode", "lesson")
                if not all([grade, subject, book, chapter]):
                    return self._send_json(400, {"error": "Missing grade, subject, book, or chapter"})

                outline = get_chapter_teaching_outline(
                    conn, grade, subject, book, chapter, chapter_number=chap_num
                )
                if not outline:
                    return self._send_json(404, {"error": "Canonical chapter not found"})

                chap = outline["chapter"]
                # Reuse existing active session for THIS student + chapter if present
                existing = conn.execute(
                    "SELECT * FROM lesson_sessions WHERE student_id = ? AND canonical_chapter_id = ? "
                    "AND status IN ('in_progress', 'paused') ORDER BY updated_at DESC LIMIT 1",
                    (auth.student_id, chap["id"]),
                ).fetchone()
                if existing:
                    return self._send_json(200, {"session": dict(existing), "outline": outline})

                prof = conn.execute("SELECT preferred_language FROM student_profiles WHERE id = ?", (auth.student_id,)).fetchone()
                pref_lang = (prof["preferred_language"] if prof and prof["preferred_language"] else "English (India)")
                total_items = sum(len(v) for v in outline["source_derived_outline"].values())
                total_steps = max(total_items, 3)
                cur = conn.execute(
                    "INSERT INTO lesson_sessions "
                    "(student_id, canonical_chapter_id, grade, subject, book, chapter, chapter_number, mode, preferred_language, status, current_step_index, total_steps, progress_percent) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'in_progress', 0, ?, 0)",
                    (auth.student_id, chap["id"], grade, subject, book, chapter, chap["chapter_number"], mode, pref_lang, total_steps),
                )
                conn.commit()
                sess = dict(conn.execute("SELECT * FROM lesson_sessions WHERE id = ?", (cur.lastrowid,)).fetchone())
                return self._send_json(201, {"session": sess, "outline": outline})

            if path == "/api/ask":
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    if body.get("conversation_id"):
                        assert_student_ownership(conn, auth, table="chat_conversations", record_id=int(body["conversation_id"]))
                    if body.get("session_id"):
                        assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(body["session_id"]))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                question = (body.get("question") or "").strip()
                grade = body.get("grade")
                subject = body.get("subject")
                book = body.get("book")
                chapter = body.get("chapter")
                conv_id = body.get("conversation_id")
                attachment_name = body.get("attachment_name")
                attachment_type = body.get("attachment_type")

                if not question:
                    return self._send_json(400, {"error": "Question cannot be empty"})

                if attachment_name:
                    ext = os.path.splitext(attachment_name)[1].lower()
                    if ext not in ALLOWED_UPLOAD_EXTS:
                        return self._send_json(400, {"error": f"Unsupported file type: {ext}. Allowed: PNG, JPG, WEBP, PDF."})

                if not conv_id:
                    title = question[:48] + ("..." if len(question) > 48 else "")
                    cur = conn.execute(
                        "INSERT INTO chat_conversations (student_id, title, grade, subject, chapter) VALUES (?, ?, ?, ?, ?)",
                        (auth.student_id, title, grade, subject, chapter),
                    )
                    conv_id = cur.lastrowid

                conn.execute(
                    "INSERT INTO chat_messages (conversation_id, role, content, attachment_name, attachment_type) "
                    "VALUES (?, 'student', ?, ?, ?)",
                    (conv_id, question, attachment_name, attachment_type),
                )

                session_id = body.get("session_id")
                preferred_language = body.get("preferred_language")
                try:
                    tutor_res = ENGINE.answer_tutor_question(
                        conn,
                        question=question,
                        grade=grade,
                        subject=subject,
                        book=book,
                        chapter=chapter,
                        concept_title=body.get("concept_title"),
                        attachment_name=attachment_name,
                        preferred_language=preferred_language,
                        session_id=int(session_id) if session_id else None,
                        conversation_id=int(conv_id) if conv_id else None,
                    )
                    reply = tutor_res["reply"]
                    response_kind = tutor_res["response_kind"]
                    sources = tutor_res["sources"]
                    active_lang = tutor_res["preferred_language"]
                except ProviderUnavailableError as exc:
                    active_lang = preferred_language or "English"
                    hits = retrieve_knowledge_for_question(
                        conn, question, grade=grade, subject=subject, book=book, chapter=chapter, limit=5
                    )
                    sources = [
                        {
                            "title": h["title"],
                            "grade": h["grade"],
                            "subject": h["subject"],
                            "chapter": h["chapter"],
                            "source_origin": h["source_origin"],
                            "page_or_timestamp_ref": h["page_or_timestamp_ref"],
                            "source_reference": h["source_reference"],
                        }
                        for h in hits
                    ]
                    if hits:
                        reply = (
                            "AI tutoring is temporarily unavailable ("
                            + exc.message
                            + "), but here are verified curriculum excerpts:\n"
                            + "\n".join(f"- {h['title']}: {h['content']}" for h in hits)
                        )
                        response_kind = "source_derived"
                    else:
                        reply = (
                            f"Tutoring is temporarily unavailable ({exc.code}): {exc.message} "
                            "No verified curriculum knowledge matched this question yet."
                        )
                        response_kind = exc.code

                conn.execute(
                    "INSERT INTO chat_messages (conversation_id, role, content, sources_json, response_kind) "
                    "VALUES (?, 'mimo', ?, ?, ?)",
                    (conv_id, reply, json.dumps(sources), response_kind),
                )
                conn.execute(
                    "UPDATE chat_conversations SET updated_at = datetime('now') WHERE id = ?",
                    (conv_id,),
                )
                conn.commit()
                return self._send_json(200, {
                    "conversation_id": conv_id,
                    "reply": reply,
                    "response_kind": response_kind,
                    "sources": sources,
                    "preferred_language": active_lang,
                })

            if path == "/api/saved-questions":
                try:
                    auth = resolve_auth_context(conn, self.headers)
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                grade = body.get("grade") or ""
                subject = body.get("subject") or ""
                chapter = body.get("chapter") or ""
                question = (body.get("question") or "").strip()
                answer_summary = (body.get("answer_summary") or "").strip()
                source_ref = body.get("source_reference") or ""
                if not question:
                    return self._send_json(400, {"error": "Question is required"})
                cur = conn.execute(
                    "INSERT INTO saved_questions (student_id, grade, subject, chapter, question, answer_summary, source_reference) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (auth.student_id, grade, subject, chapter, question, answer_summary, source_ref),
                )
                conn.commit()
                return self._send_json(201, {"id": cur.lastrowid})

            if path == "/api/upload-validate":
                name = body.get("name") or ""
                size = int(body.get("size") or 0)
                ext = os.path.splitext(name)[1].lower()
                if ext not in ALLOWED_UPLOAD_EXTS:
                    return self._send_json(400, {"valid": False, "error": f"Unsupported file type {ext}. Allowed: PNG, JPG, WEBP, PDF."})
                if size <= 0 or size > MAX_UPLOAD_BYTES:
                    return self._send_json(400, {"valid": False, "error": "File size must be between 1 byte and 10 MB."})
                return self._send_json(200, {"valid": True, "name": name, "ext": ext, "size": size})

            if path == "/api/classroom/slides/generate":
                sid = body.get("session_id")
                if not sid:
                    return self._send_json(400, {"error": "Missing session_id"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                    return self._send_json(200, ENGINE.ensure_slide_lesson(conn, int(sid)))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                except ProviderUnavailableError as exc:
                    return self._send_json(503, {"error": exc.message, "code": exc.code, "retryable": exc.retryable})

            if path == "/api/classroom/slides/advance":
                sid = body.get("session_id")
                idx = body.get("slide_index")
                if sid is None or idx is None:
                    return self._send_json(400, {"error": "Missing session_id or slide_index"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                return self._send_json(200, ENGINE.advance_slide(
                    conn,
                    int(sid),
                    int(idx),
                    mark_completed_slide_id=body.get("mark_completed_slide_id"),
                    narration_enabled=body.get("narration_enabled"),
                ))

            if path == "/api/classroom/slides/answer":
                sid = body.get("session_id")
                slide_id = body.get("slide_id")
                ans = (body.get("answer") or "").strip()
                if not sid or not slide_id or not ans:
                    return self._send_json(400, {"error": "Missing session_id, slide_id, or answer"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                    return self._send_json(200, ENGINE.evaluate_slide_answer(conn, int(sid), int(slide_id), ans))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                except ProviderUnavailableError as exc:
                    return self._send_json(503, {"error": exc.message, "code": exc.code, "retryable": exc.retryable})

            if path == "/api/classroom/slides/hint":
                sid = body.get("session_id")
                slide_id = body.get("slide_id")
                if not sid or not slide_id:
                    return self._send_json(400, {"error": "Missing session_id or slide_id"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                return self._send_json(200, ENGINE.request_slide_hint(conn, int(sid), int(slide_id)))

            if path == "/api/classroom/visuals":
                sid = body.get("session_id")
                canonical_chapter_id = body.get("canonical_chapter_id")
                grade = body.get("grade") or ""
                subject = body.get("subject") or ""
                book = body.get("book") or ""
                chapter = body.get("chapter") or ""
                language = body.get("language") or ""

                if sid is not None:
                    try:
                        auth = resolve_auth_context(conn, self.headers)
                        assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                    except AuthError as exc:
                        return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                    sess_row = conn.execute(
                        "SELECT ls.canonical_chapter_id, g.name AS grade, s.name AS subject, "
                        "b.name AS book, c.chapter_name AS chapter, "
                        "COALESCE(ls.preferred_language, 'English') AS preferred_language "
                        "FROM lesson_sessions ls "
                        "JOIN canonical_chapters c ON c.id = ls.canonical_chapter_id "
                        "JOIN books b ON b.id = c.book_id "
                        "JOIN subjects s ON s.id = b.subject_id "
                        "JOIN grades g ON g.id = s.grade_id "
                        "WHERE ls.id = ?",
                        (int(sid),),
                    ).fetchone()
                    if not sess_row:
                        return self._send_json(404, {"error": "Session not found"})
                    canonical_chapter_id = sess_row["canonical_chapter_id"]
                    grade = grade or sess_row["grade"]
                    subject = subject or sess_row["subject"]
                    book = book or sess_row["book"]
                    chapter = chapter or sess_row["chapter"]
                    language = language or sess_row["preferred_language"]

                if not all([grade, subject, book, chapter]):
                    return self._send_json(400, {"error": "Missing session_id or grade/subject/book/chapter"})

                lang_norm = "Hindi" if str(language).lower() in ("hi", "hindi") else ("English" if str(language).lower() in ("en", "english", "") else str(language))
                custom_req = body.get("custom_request") or ""
                admin_token = os.environ.get("MIMO_ADMIN_TOKEN", "")
                req_admin = self.headers.get("X-Admin-Token", "")
                is_admin = bool(admin_token and req_admin == admin_token)
                allow_refresh = bool(body.get("force_refresh", False)) and (bool(custom_req.strip()) or is_admin)
                master_slide_id = body.get("slide_id") or body.get("master_slide_id")

                try:
                    result = generate_classroom_visuals(
                        conn,
                        GATEWAY,
                        canonical_chapter_id=int(canonical_chapter_id) if canonical_chapter_id else None,
                        grade=grade,
                        subject=subject,
                        book=book,
                        chapter=chapter,
                        topic=body.get("topic") or chapter,
                        objective=body.get("objective") or f"Understand {chapter}",
                        explanation=body.get("explanation") or "",
                        language=lang_norm,
                        custom_request=custom_req,
                        force_refresh=allow_refresh,
                        master_slide_id=int(master_slide_id) if master_slide_id else None,
                        session_id=int(sid) if sid is not None else None,
                    )
                    return self._send_json(200, result)
                except ProviderUnavailableError as exc:
                    return self._send_json(503, {"error": exc.message, "code": exc.code, "retryable": exc.retryable})

            if path == "/api/chapter-journey/generate":
                sid = body.get("session_id")
                if not sid:
                    return self._send_json(400, {"error": "Missing session_id"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                    return self._send_json(200, ensure_chapter_journey(conn, GATEWAY, student_id=auth.student_id, session_id=int(sid)))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                except ProviderUnavailableError as exc:
                    return self._send_json(503, {"error": exc.message, "code": exc.code, "retryable": exc.retryable})

            if path == "/api/chapter-journey/stage":
                sid = body.get("session_id")
                stage = body.get("stage")
                if not sid or not stage:
                    return self._send_json(400, {"error": "Missing session_id or stage"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    sess_row = assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                    prog = update_journey_stage(
                        conn,
                        student_id=auth.student_id,
                        canonical_chapter_id=int(sess_row["canonical_chapter_id"]),
                        stage=str(stage),
                        topic_index=int(body.get("topic_index") or 0),
                        completed_topic_index=body.get("completed_topic_index"),
                    )
                    return self._send_json(200, {"progress": prog})
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                except ValueError as exc:
                    return self._send_json(400, {"error": str(exc)})

            if path == "/api/chapter-journey/quiz":
                sid = body.get("session_id")
                question = body.get("question")
                ans = (body.get("answer") or "").strip()
                if not sid or not isinstance(question, dict) or not ans:
                    return self._send_json(400, {"error": "Missing session_id, question, or answer"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    sess_row = assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                    res = evaluate_journey_quiz(
                        conn,
                        GATEWAY,
                        student_id=auth.student_id,
                        session_id=int(sid),
                        canonical_chapter_id=int(sess_row["canonical_chapter_id"]),
                        topic_index=int(body.get("topic_index") or 0),
                        question=question,
                        student_answer=ans,
                        difficulty=str(body.get("difficulty") or "medium"),
                        is_final_assessment=bool(body.get("is_final_assessment", False)),
                    )
                    return self._send_json(200, res)
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})

            if path == "/api/master-lessons/regenerate":
                admin_token = os.environ.get("MIMO_ADMIN_TOKEN", "")
                req_admin = self.headers.get("X-Admin-Token", "")
                if not admin_token or req_admin != admin_token:
                    return self._send_json(403, {"error": "Admin authorization required"})
                cid = body.get("canonical_chapter_id")
                if not cid:
                    return self._send_json(400, {"error": "Missing canonical_chapter_id"})
                lang = body.get("language") or "English"
                next_v = bump_master_lesson_version(conn, int(cid), language=lang)
                return self._send_json(200, {"ok": True, "canonical_chapter_id": int(cid), "language": lang, "next_lesson_version": next_v})

            if path == "/api/classroom/outline":
                sid = body.get("session_id")
                if not sid:
                    return self._send_json(400, {"error": "Missing session_id"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                    return self._send_json(200, ENGINE.ensure_chapter_outline(conn, int(sid)))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                except ProviderUnavailableError as exc:
                    return self._send_json(503, {"error": exc.message, "code": exc.code, "retryable": exc.retryable})

            if path == "/api/classroom/answer":
                sid = body.get("session_id")
                cid = body.get("concept_id")
                ans = (body.get("answer") or "").strip()
                if not sid or not cid or not ans:
                    return self._send_json(400, {"error": "Missing session_id, concept_id, or answer"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                    return self._send_json(200, ENGINE.evaluate_student_answer(conn, int(sid), int(cid), ans))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                except ProviderUnavailableError as exc:
                    return self._send_json(503, {"error": exc.message, "code": exc.code, "retryable": exc.retryable})

            if path == "/api/classroom/hint":
                sid = body.get("session_id")
                cid = body.get("concept_id")
                if not sid or not cid:
                    return self._send_json(400, {"error": "Missing session_id or concept_id"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                return self._send_json(200, ENGINE.request_hint(conn, int(sid), int(cid)))

            if path == "/api/classroom/simpler":
                sid = body.get("session_id")
                cid = body.get("concept_id")
                if not sid or not cid:
                    return self._send_json(400, {"error": "Missing session_id or concept_id"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                return self._send_json(200, ENGINE.request_simpler_explanation(conn, int(sid), int(cid)))

            if path == "/api/classroom/complete":
                sid = body.get("session_id")
                if not sid:
                    return self._send_json(400, {"error": "Missing session_id"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                return self._send_json(200, ENGINE.complete_lesson(conn, int(sid)))

            if path == "/api/knowledge-check":
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    if body.get("session_id") is not None:
                        assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(body["session_id"]))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                streak_info = record_qualifying_streak_activity(
                    conn, "knowledge_check", reference_id=body.get("session_id"), student_id=auth.student_id
                )
                return self._send_json(200, {"ok": True, **streak_info})

            return self._send_json(404, {"error": f"Unknown endpoint: {path}"})
        finally:
            conn.close()

    def do_PATCH(self):
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            body = self._read_json()
        except Exception:
            return self._send_json(400, {"error": "Invalid JSON body"})

        conn = get_connection(self.db_path)
        try:
            if path == "/api/profile":
                try:
                    auth = resolve_auth_context(conn, self.headers)
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                allowed = (
                    "name", "grade", "daily_goal_minutes", "voice_enabled",
                    "voice_speed", "theme", "notifications_enabled", "onboarding_completed",
                    "preferred_language", "preferred_voice_id",
                )
                updates = []
                params = []
                for k in allowed:
                    if k in body:
                        updates.append(f"{k} = ?")
                        params.append(body[k])
                if not updates:
                    return self._send_json(400, {"error": "No valid profile fields supplied"})
                updates.append("updated_at = datetime('now')")
                params.append(auth.student_id)
                conn.execute(f"UPDATE student_profiles SET {', '.join(updates)} WHERE id = ?", params)
                conn.commit()
                row = dict(conn.execute("SELECT * FROM student_profiles WHERE id = ?", (auth.student_id,)).fetchone())
                return self._send_json(200, {"profile": row})

            if path.startswith("/api/sessions/"):
                sid = path.split("/")[-1]
                if not sid.isdigit():
                    return self._send_json(400, {"error": "Invalid session id"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    existing = assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                status = body.get("status", existing["status"])
                step_idx = int(body.get("current_step_index", existing["current_step_index"]))
                total_steps = max(1, int(body.get("total_steps", existing["total_steps"])))
                progress = min(100, max(0, int(round((step_idx / total_steps) * 100))))
                if status == "completed":
                    progress = 100
                completed_at = "datetime('now')" if status == "completed" else "NULL"
                conn.execute(
                    f"UPDATE lesson_sessions SET status = ?, current_step_index = ?, total_steps = ?, "
                    f"progress_percent = ?, updated_at = datetime('now'), completed_at = {completed_at} "
                    f"WHERE id = ?",
                    (status, step_idx, total_steps, progress, int(sid)),
                )
                conn.commit()
                if status == "completed":
                    record_qualifying_streak_activity(conn, "completed_lesson", reference_id=int(sid), student_id=auth.student_id)
                updated = dict(conn.execute("SELECT * FROM lesson_sessions WHERE id = ?", (int(sid),)).fetchone())
                return self._send_json(200, {"session": updated})

            if path == "/api/classroom/slides/generate":
                sid = body.get("session_id")
                if not sid:
                    return self._send_json(400, {"error": "Missing session_id"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                    return self._send_json(200, ENGINE.ensure_slide_lesson(conn, int(sid)))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                except ProviderUnavailableError as exc:
                    return self._send_json(503, {"error": exc.message, "code": exc.code, "retryable": exc.retryable})

            if path == "/api/classroom/slides/advance":
                sid = body.get("session_id")
                idx = body.get("slide_index")
                if sid is None or idx is None:
                    return self._send_json(400, {"error": "Missing session_id or slide_index"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                return self._send_json(200, ENGINE.advance_slide(
                    conn,
                    int(sid),
                    int(idx),
                    mark_completed_slide_id=body.get("mark_completed_slide_id"),
                    narration_enabled=body.get("narration_enabled"),
                ))

            if path == "/api/classroom/slides/answer":
                sid = body.get("session_id")
                slide_id = body.get("slide_id")
                ans = (body.get("answer") or "").strip()
                if not sid or not slide_id or not ans:
                    return self._send_json(400, {"error": "Missing session_id, slide_id, or answer"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                    return self._send_json(200, ENGINE.evaluate_slide_answer(conn, int(sid), int(slide_id), ans))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                except ProviderUnavailableError as exc:
                    return self._send_json(503, {"error": exc.message, "code": exc.code, "retryable": exc.retryable})

            if path == "/api/classroom/slides/hint":
                sid = body.get("session_id")
                slide_id = body.get("slide_id")
                if not sid or not slide_id:
                    return self._send_json(400, {"error": "Missing session_id or slide_id"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                return self._send_json(200, ENGINE.request_slide_hint(conn, int(sid), int(slide_id)))

            if path == "/api/classroom/visuals":
                sid = body.get("session_id")
                canonical_chapter_id = body.get("canonical_chapter_id")
                grade = body.get("grade") or ""
                subject = body.get("subject") or ""
                book = body.get("book") or ""
                chapter = body.get("chapter") or ""
                language = body.get("language") or ""

                if sid is not None:
                    try:
                        auth = resolve_auth_context(conn, self.headers)
                        assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                    except AuthError as exc:
                        return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                    sess_row = conn.execute(
                        "SELECT ls.canonical_chapter_id, g.name AS grade, s.name AS subject, "
                        "b.name AS book, c.chapter_name AS chapter, "
                        "COALESCE(ls.preferred_language, 'English') AS preferred_language "
                        "FROM lesson_sessions ls "
                        "JOIN canonical_chapters c ON c.id = ls.canonical_chapter_id "
                        "JOIN books b ON b.id = c.book_id "
                        "JOIN subjects s ON s.id = b.subject_id "
                        "JOIN grades g ON g.id = s.grade_id "
                        "WHERE ls.id = ?",
                        (int(sid),),
                    ).fetchone()
                    if not sess_row:
                        return self._send_json(404, {"error": "Session not found"})
                    canonical_chapter_id = sess_row["canonical_chapter_id"]
                    grade = grade or sess_row["grade"]
                    subject = subject or sess_row["subject"]
                    book = book or sess_row["book"]
                    chapter = chapter or sess_row["chapter"]
                    language = language or sess_row["preferred_language"]

                if not all([grade, subject, book, chapter]):
                    return self._send_json(400, {"error": "Missing session_id or grade/subject/book/chapter"})

                lang_norm = "Hindi" if str(language).lower() in ("hi", "hindi") else ("English" if str(language).lower() in ("en", "english", "") else str(language))
                custom_req = body.get("custom_request") or ""
                admin_token = os.environ.get("MIMO_ADMIN_TOKEN", "")
                req_admin = self.headers.get("X-Admin-Token", "")
                is_admin = bool(admin_token and req_admin == admin_token)
                allow_refresh = bool(body.get("force_refresh", False)) and (bool(custom_req.strip()) or is_admin)
                master_slide_id = body.get("slide_id") or body.get("master_slide_id")

                try:
                    result = generate_classroom_visuals(
                        conn,
                        GATEWAY,
                        canonical_chapter_id=int(canonical_chapter_id) if canonical_chapter_id else None,
                        grade=grade,
                        subject=subject,
                        book=book,
                        chapter=chapter,
                        topic=body.get("topic") or chapter,
                        objective=body.get("objective") or f"Understand {chapter}",
                        explanation=body.get("explanation") or "",
                        language=lang_norm,
                        custom_request=custom_req,
                        force_refresh=allow_refresh,
                        master_slide_id=int(master_slide_id) if master_slide_id else None,
                        session_id=int(sid) if sid is not None else None,
                    )
                    return self._send_json(200, result)
                except ProviderUnavailableError as exc:
                    return self._send_json(503, {"error": exc.message, "code": exc.code, "retryable": exc.retryable})

            if path == "/api/chapter-journey/generate":
                sid = body.get("session_id")
                if not sid:
                    return self._send_json(400, {"error": "Missing session_id"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                    return self._send_json(200, ensure_chapter_journey(conn, GATEWAY, student_id=auth.student_id, session_id=int(sid)))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                except ProviderUnavailableError as exc:
                    return self._send_json(503, {"error": exc.message, "code": exc.code, "retryable": exc.retryable})

            if path == "/api/chapter-journey/stage":
                sid = body.get("session_id")
                stage = body.get("stage")
                if not sid or not stage:
                    return self._send_json(400, {"error": "Missing session_id or stage"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    sess_row = assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                    prog = update_journey_stage(
                        conn,
                        student_id=auth.student_id,
                        canonical_chapter_id=int(sess_row["canonical_chapter_id"]),
                        stage=str(stage),
                        topic_index=int(body.get("topic_index") or 0),
                        completed_topic_index=body.get("completed_topic_index"),
                    )
                    return self._send_json(200, {"progress": prog})
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                except ValueError as exc:
                    return self._send_json(400, {"error": str(exc)})

            if path == "/api/chapter-journey/quiz":
                sid = body.get("session_id")
                question = body.get("question")
                ans = (body.get("answer") or "").strip()
                if not sid or not isinstance(question, dict) or not ans:
                    return self._send_json(400, {"error": "Missing session_id, question, or answer"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    sess_row = assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                    res = evaluate_journey_quiz(
                        conn,
                        GATEWAY,
                        student_id=auth.student_id,
                        session_id=int(sid),
                        canonical_chapter_id=int(sess_row["canonical_chapter_id"]),
                        topic_index=int(body.get("topic_index") or 0),
                        question=question,
                        student_answer=ans,
                        difficulty=str(body.get("difficulty") or "medium"),
                        is_final_assessment=bool(body.get("is_final_assessment", False)),
                    )
                    return self._send_json(200, res)
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})

            if path == "/api/master-lessons/regenerate":
                admin_token = os.environ.get("MIMO_ADMIN_TOKEN", "")
                req_admin = self.headers.get("X-Admin-Token", "")
                if not admin_token or req_admin != admin_token:
                    return self._send_json(403, {"error": "Admin authorization required"})
                cid = body.get("canonical_chapter_id")
                if not cid:
                    return self._send_json(400, {"error": "Missing canonical_chapter_id"})
                lang = body.get("language") or "English"
                next_v = bump_master_lesson_version(conn, int(cid), language=lang)
                return self._send_json(200, {"ok": True, "canonical_chapter_id": int(cid), "language": lang, "next_lesson_version": next_v})

            if path == "/api/classroom/outline":
                sid = body.get("session_id")
                if not sid:
                    return self._send_json(400, {"error": "Missing session_id"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                    return self._send_json(200, ENGINE.ensure_chapter_outline(conn, int(sid)))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                except ProviderUnavailableError as exc:
                    return self._send_json(503, {"error": exc.message, "code": exc.code, "retryable": exc.retryable})

            if path == "/api/classroom/answer":
                sid = body.get("session_id")
                cid = body.get("concept_id")
                ans = (body.get("answer") or "").strip()
                if not sid or not cid or not ans:
                    return self._send_json(400, {"error": "Missing session_id, concept_id, or answer"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                    return self._send_json(200, ENGINE.evaluate_student_answer(conn, int(sid), int(cid), ans))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                except ProviderUnavailableError as exc:
                    return self._send_json(503, {"error": exc.message, "code": exc.code, "retryable": exc.retryable})

            if path == "/api/classroom/hint":
                sid = body.get("session_id")
                cid = body.get("concept_id")
                if not sid or not cid:
                    return self._send_json(400, {"error": "Missing session_id or concept_id"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                return self._send_json(200, ENGINE.request_hint(conn, int(sid), int(cid)))

            if path == "/api/classroom/simpler":
                sid = body.get("session_id")
                cid = body.get("concept_id")
                if not sid or not cid:
                    return self._send_json(400, {"error": "Missing session_id or concept_id"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                return self._send_json(200, ENGINE.request_simpler_explanation(conn, int(sid), int(cid)))

            if path == "/api/classroom/complete":
                sid = body.get("session_id")
                if not sid:
                    return self._send_json(400, {"error": "Missing session_id"})
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(sid))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                return self._send_json(200, ENGINE.complete_lesson(conn, int(sid)))

            if path == "/api/knowledge-check":
                try:
                    auth = resolve_auth_context(conn, self.headers)
                    if body.get("session_id") is not None:
                        assert_student_ownership(conn, auth, table="lesson_sessions", record_id=int(body["session_id"]))
                except AuthError as exc:
                    return self._send_json(exc.status, {"error": exc.message, "code": exc.code})
                streak_info = record_qualifying_streak_activity(
                    conn, "knowledge_check", reference_id=body.get("session_id"), student_id=auth.student_id
                )
                return self._send_json(200, {"ok": True, **streak_info})

            return self._send_json(404, {"error": f"Unknown endpoint: {path}"})
        finally:
            conn.close()


class MimoHTTPServer(ThreadingHTTPServer):
    # Prevent silent port shadowing on Windows when a process is already bound to port 8000
    allow_reuse_address = False


def run_server(host: str = HOST, port: int = PORT, db_path: str = DEFAULT_DB):
    conn = get_connection(db_path)
    apply_migrations(conn)
    conn.close()
    MimoHandler.db_path = db_path
    server = MimoHTTPServer((host, port), MimoHandler)
    print(f"Mimo backend listening on http://{host}:{port}")
    server.serve_forever()


if __name__ == "__main__":
    run_server()
