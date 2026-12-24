"""Structured Master Lessons (Topics -> Lessons -> 13 Slide Types) with singleflight & DB lease concurrency."""

import hashlib
import json
import sqlite3
import threading
import time
import uuid
from typing import Optional

from mimo_curriculum.language import build_language_system_instruction, validate_response_language
from mimo_curriculum.llm_gateway import LLMGateway, ProviderUnavailableError
from mimo_curriculum.retrieval import get_chapter_overview

VALID_SLIDE_TYPES = (
    "introduction",
    "concept_explanation",
    "definition",
    "diagram",
    "comparison",
    "step_by_step",
    "worked_example",
    "real_world_application",
    "mcq",
    "true_false",
    "short_answer",
    "knowledge_check",
    "recap",
)

INTERACTIVE_QUESTION_TYPES = {"mcq", "true_false", "short_answer", "knowledge_check"}
VISUAL_STUDY_TYPES = {"diagram", "worked_example", "step_by_step", "comparison"}
LEASE_TTL_SECONDS = 90

_INFLIGHT_LOCK = threading.Lock()
_INFLIGHT_EVENTS: dict[tuple, threading.Event] = {}


def estimate_lesson_duration_minutes(slides: list[dict]) -> int:
    """Estimate realistic lesson duration from narration length, visuals, and questions."""
    if not slides:
        return 5
    total_mins = 1.0
    for s in slides:
        narration = str(s.get("narration_text") or "")
        words = len(narration.split())
        total_mins += words / 120.0
        stype = str(s.get("slide_type") or "")
        if stype in INTERACTIVE_QUESTION_TYPES:
            total_mins += 1.5
        elif stype in VISUAL_STUDY_TYPES:
            total_mins += 1.0
        else:
            total_mins += 0.4
    return max(5, min(45, round(total_mins)))


def _normalize_slide(raw: dict, idx: int) -> dict:
    stype = str(raw.get("slide_type") or "concept_explanation").strip().lower()
    if stype not in VALID_SLIDE_TYPES:
        stype = "concept_explanation"

    content = raw.get("content")
    if not isinstance(content, dict):
        content = {"bullets": [str(raw.get("explanation") or raw.get("summary") or "")]}

    question = raw.get("question")
    if not isinstance(question, dict):
        question = {}

    return {
        "slide_order": idx,
        "slide_type": stype,
        "title": str(raw.get("title") or f"Slide {idx + 1}"),
        "content": content,
        "narration_text": str(raw.get("narration_text") or content.get("summary") or ""),
        "diagram_spec": str(raw.get("diagram_spec") or ""),
        "question": question,
        "hint_1": str(raw.get("hint_1") or ""),
        "hint_2": str(raw.get("hint_2") or ""),
        "simpler_explanation": str(raw.get("simpler_explanation") or ""),
    }


def _parse_structured_lesson_text(text: str, default_title: str) -> dict:
    """Parse tag-delimited lesson output when a smaller 7B model struggles with nested JSON."""
    blocks = [b.strip() for b in text.split("=== SLIDE ===") if b.strip()]
    header = blocks[0] if blocks and "TYPE:" not in blocks[0] else ""
    slide_blocks = blocks[1:] if header else blocks

    title = default_title
    topics = []
    objectives = []
    recap = ""
    for ln in header.splitlines():
        if ln.startswith("LESSON_TITLE:"):
            title = ln.split(":", 1)[1].strip() or default_title
        elif ln.startswith("TOPICS:"):
            topics = [x.strip() for x in ln.split(":", 1)[1].split("|") if x.strip()]
        elif ln.startswith("OBJECTIVES:"):
            objectives = [x.strip() for x in ln.split(":", 1)[1].split("|") if x.strip()]
        elif ln.startswith("RECAP:"):
            recap = ln.split(":", 1)[1].strip()

    slides = []
    for blk in slide_blocks:
        if "TYPE:" not in blk:
            continue
        fields: dict[str, str] = {}
        for ln in blk.splitlines():
            if ":" in ln:
                k, v = ln.split(":", 1)
                key = k.strip().upper()
                if key in ("TYPE", "TITLE", "BULLETS", "FORMULA", "DIAGRAM", "NARRATION", "QUESTION", "OPTIONS", "ANSWER", "HINT1", "SIMPLER"):
                    fields[key] = v.strip()
        bullets = [b.strip() for b in fields.get("BULLETS", "").split("|") if b.strip()]
        content: dict = {"bullets": bullets}
        if fields.get("FORMULA"):
            content["formula"] = fields["FORMULA"]
        question: dict = {}
        if fields.get("QUESTION"):
            question["prompt"] = fields["QUESTION"]
        if fields.get("OPTIONS"):
            question["options"] = [o.strip() for o in fields["OPTIONS"].split("|") if o.strip()]
        if fields.get("ANSWER"):
            question["correct_answer"] = fields["ANSWER"]
            question["expected_points"] = fields["ANSWER"]
        slides.append({
            "slide_type": fields.get("TYPE", "concept_explanation"),
            "title": fields.get("TITLE", f"Slide {len(slides) + 1}"),
            "content": content,
            "narration_text": fields.get("NARRATION", " ".join(bullets)),
            "diagram_spec": fields.get("DIAGRAM", ""),
            "question": question,
            "hint_1": fields.get("HINT1", ""),
            "hint_2": "",
            "simpler_explanation": fields.get("SIMPLER", ""),
        })
    return {
        "title": title,
        "topics": topics or [default_title],
        "objectives": objectives or [f"Understand {default_title}"],
        "concepts": topics or [default_title],
        "recap_summary": recap,
        "slides": slides,
    }


def _get_curriculum_version(conn: sqlite3.Connection, canonical_chapter_id: int) -> int:
    row = conn.execute(
        "SELECT curriculum_version FROM canonical_chapters WHERE id = ?",
        (canonical_chapter_id,),
    ).fetchone()
    return int(row["curriculum_version"]) if row and row["curriculum_version"] else 1


def _bind_session_to_master_lesson(
    conn: sqlite3.Connection,
    session_id: int,
    master_lesson_id: int,
    lesson_version: int,
) -> None:
    slide_count = conn.execute(
        "SELECT COUNT(*) FROM master_lesson_slides WHERE master_lesson_id = ?",
        (master_lesson_id,),
    ).fetchone()[0]
    conn.execute(
        "UPDATE lesson_sessions SET master_lesson_id = ?, current_lesson_id = ?, "
        "master_lesson_version = ?, total_steps = ?, "
        "last_active_at = datetime('now'), updated_at = datetime('now') WHERE id = ?",
        (master_lesson_id, master_lesson_id, lesson_version, max(1, int(slide_count)), session_id),
    )
    conn.commit()


def bump_master_lesson_version(
    conn: sqlite3.Connection,
    canonical_chapter_id: int,
    language: str = "English",
) -> int:
    """Supersede current active Master Lesson(s) and return the next lesson_version."""
    curr_ver = _get_curriculum_version(conn, canonical_chapter_id)
    max_row = conn.execute(
        "SELECT COALESCE(MAX(lesson_version), 0) AS max_v FROM master_lessons "
        "WHERE canonical_chapter_id = ? AND curriculum_version = ? AND language = ?",
        (canonical_chapter_id, curr_ver, language),
    ).fetchone()
    next_ver = int(max_row["max_v"]) + 1
    conn.execute(
        "UPDATE master_lessons SET is_active = 0, status = CASE WHEN status = 'ready' THEN 'superseded' ELSE status END, "
        "updated_at = datetime('now') "
        "WHERE canonical_chapter_id = ? AND curriculum_version = ? AND language = ? AND is_active = 1",
        (canonical_chapter_id, curr_ver, language),
    )
    conn.commit()
    return next_ver


def _claim_generation_lease(
    conn: sqlite3.Connection,
    *,
    chap_id: int,
    session_row: sqlite3.Row,
    curr_ver: int,
    lang: str,
    lease_token: str,
) -> tuple[Optional[int], Optional[int], Optional[sqlite3.Row]]:
    """Atomically claim or inspect a DB generation lease without holding a write lock across LLM calls.

    Returns (master_lesson_id, lesson_version, ready_row_if_already_done).
    """
    existing_ready = conn.execute(
        "SELECT * FROM master_lessons WHERE canonical_chapter_id = ? AND curriculum_version = ? "
        "AND lesson_order = 0 AND language = ? AND is_active = 1 AND status = 'ready' "
        "ORDER BY lesson_version DESC LIMIT 1",
        (chap_id, curr_ver, lang),
    ).fetchone()
    if existing_ready:
        return None, None, existing_ready

    # Check if an active generating/failed row exists for the next version slot
    active_row = conn.execute(
        "SELECT * FROM master_lessons WHERE canonical_chapter_id = ? AND curriculum_version = ? "
        "AND lesson_order = 0 AND language = ? AND is_active = 1 "
        "ORDER BY lesson_version DESC LIMIT 1",
        (chap_id, curr_ver, lang),
    ).fetchone()

    if active_row:
        if active_row["status"] == "ready":
            return None, None, active_row
        # Try to atomically claim failed or expired generating lease
        cur = conn.execute(
            "UPDATE master_lessons SET status = 'generating', lease_token = ?, "
            "lease_expires_at = datetime('now', ?), updated_at = datetime('now') "
            "WHERE id = ? AND (status = 'failed' OR (status = 'generating' AND (lease_expires_at IS NULL OR lease_expires_at <= datetime('now'))))",
            (lease_token, f"+{LEASE_TTL_SECONDS} seconds", active_row["id"]),
        )
        conn.commit()
        if cur.rowcount == 1:
            return int(active_row["id"]), int(active_row["lesson_version"]), None
        return None, None, None

    # No active row: insert a new generating row at max(lesson_version) + 1
    max_row = conn.execute(
        "SELECT COALESCE(MAX(lesson_version), 0) AS max_v FROM master_lessons "
        "WHERE canonical_chapter_id = ? AND curriculum_version = ? AND language = ?",
        (chap_id, curr_ver, lang),
    ).fetchone()
    next_ver = int(max_row["max_v"]) + 1
    try:
        cur = conn.execute(
            "INSERT INTO master_lessons "
            "(canonical_chapter_id, grade, subject, book, chapter_name, chapter_number, "
            "curriculum_version, lesson_version, lesson_order, language, status, is_active, "
            "lease_token, lease_expires_at, title) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, 'generating', 1, ?, datetime('now', ?), ?)",
            (
                chap_id,
                session_row["grade"],
                session_row["subject"],
                session_row["book"],
                session_row["chapter"],
                session_row["chapter_number"] or "",
                curr_ver,
                next_ver,
                lang,
                lease_token,
                f"+{LEASE_TTL_SECONDS} seconds",
                session_row["chapter"],
            ),
        )
        conn.commit()
        return int(cur.lastrowid), next_ver, None
    except sqlite3.IntegrityError:
        conn.rollback()
        return None, None, None


def generate_and_store_lesson(
    conn: sqlite3.Connection,
    gateway: LLMGateway,
    session_row: sqlite3.Row,
    extract_json_fn,
) -> dict:
    """Reuse or lazily generate a versioned Master Lesson with singleflight + DB lease safety."""
    chap_id = session_row["canonical_chapter_id"]
    lang = (
        session_row["preferred_language"]
        if "preferred_language" in session_row.keys() and session_row["preferred_language"]
        else "English"
    )
    curr_ver = _get_curriculum_version(conn, chap_id)

    # 1. Version pinning: if this session already bound to a Master Lesson in this language, keep it!
    pinned_id = session_row["master_lesson_id"] if "master_lesson_id" in session_row.keys() else None
    if pinned_id:
        pinned = conn.execute(
            "SELECT * FROM master_lessons WHERE id = ? AND status IN ('ready', 'superseded')",
            (pinned_id,),
        ).fetchone()
        if pinned and pinned["language"] == lang:
            _bind_session_to_master_lesson(conn, session_row["id"], pinned["id"], pinned["lesson_version"])
            return load_lesson_bundle(conn, session_row["id"], pinned["id"])

    # 2. Fast-path reuse of latest active ready Master Lesson
    existing_ready = conn.execute(
        "SELECT * FROM master_lessons WHERE canonical_chapter_id = ? AND curriculum_version = ? "
        "AND lesson_order = 0 AND language = ? AND is_active = 1 AND status = 'ready' "
        "ORDER BY lesson_version DESC LIMIT 1",
        (chap_id, curr_ver, lang),
    ).fetchone()
    if existing_ready:
        _bind_session_to_master_lesson(conn, session_row["id"], existing_ready["id"], existing_ready["lesson_version"])
        return load_lesson_bundle(conn, session_row["id"], existing_ready["id"])

    # 3. Singleflight coordination for concurrent requests in the same process
    sf_key = (chap_id, curr_ver, 0, lang)
    is_leader = False
    with _INFLIGHT_LOCK:
        ev = _INFLIGHT_EVENTS.get(sf_key)
        if ev is None:
            ev = threading.Event()
            _INFLIGHT_EVENTS[sf_key] = ev
            is_leader = True

    if not is_leader:
        ev.wait(timeout=60)
        ready_after = conn.execute(
            "SELECT * FROM master_lessons WHERE canonical_chapter_id = ? AND curriculum_version = ? "
            "AND lesson_order = 0 AND language = ? AND is_active = 1 AND status = 'ready' "
            "ORDER BY lesson_version DESC LIMIT 1",
            (chap_id, curr_ver, lang),
        ).fetchone()
        if ready_after:
            _bind_session_to_master_lesson(conn, session_row["id"], ready_after["id"], ready_after["lesson_version"])
            return load_lesson_bundle(conn, session_row["id"], ready_after["id"])
        raise ProviderUnavailableError("generation_failed", "Concurrent Master Lesson generation did not complete.", retryable=True)

    lease_token = uuid.uuid4().hex
    master_id: Optional[int] = None
    lesson_ver: Optional[int] = None
    try:
        # Claim DB lease (brief write transaction, released before LLM call)
        master_id, lesson_ver, already_ready = _claim_generation_lease(
            conn, chap_id=chap_id, session_row=session_row, curr_ver=curr_ver, lang=lang, lease_token=lease_token
        )
        if already_ready:
            _bind_session_to_master_lesson(conn, session_row["id"], already_ready["id"], already_ready["lesson_version"])
            return load_lesson_bundle(conn, session_row["id"], already_ready["id"])

        # Another process holds an active non-expired lease: poll briefly until ready or expired
        if master_id is None:
            for _ in range(30):
                time.sleep(0.5)
                ready_row = conn.execute(
                    "SELECT * FROM master_lessons WHERE canonical_chapter_id = ? AND curriculum_version = ? "
                    "AND lesson_order = 0 AND language = ? AND is_active = 1 AND status = 'ready' "
                    "ORDER BY lesson_version DESC LIMIT 1",
                    (chap_id, curr_ver, lang),
                ).fetchone()
                if ready_row:
                    _bind_session_to_master_lesson(conn, session_row["id"], ready_row["id"], ready_row["lesson_version"])
                    return load_lesson_bundle(conn, session_row["id"], ready_row["id"])
                master_id, lesson_ver, already_ready = _claim_generation_lease(
                    conn, chap_id=chap_id, session_row=session_row, curr_ver=curr_ver, lang=lang, lease_token=lease_token
                )
                if already_ready:
                    _bind_session_to_master_lesson(conn, session_row["id"], already_ready["id"], already_ready["lesson_version"])
                    return load_lesson_bundle(conn, session_row["id"], already_ready["id"])
                if master_id is not None:
                    break

        if master_id is None:
            raise ProviderUnavailableError("generation_in_progress", "Master Lesson generation is in progress; please retry.", retryable=True)

        # Build prompt strictly from curriculum metadata (NO student PII/answers/history)
        overview = get_chapter_overview(
            conn,
            session_row["grade"],
            session_row["subject"],
            session_row["book"],
            session_row["chapter"],
            session_row["chapter_number"],
        )
        source_snippets = []
        if overview and overview["knowledge"]:
            for k in overview["knowledge"][:6]:
                source_snippets.append(f"[{k['knowledge_type']}] {k['title']}: {k['content']}")

        subj_lower = str(session_row["subject"] or "").lower()
        if "math" in subj_lower:
            visual_guidance = "Use equations, worked step-by-step solutions, number lines, or geometric relationships in diagram_spec."
        elif "phys" in subj_lower:
            visual_guidance = "Use labelled force/motion diagrams and formulas in diagram_spec (e.g. 'Object -> Force (Fc) -> Center')."
        elif "chem" in subj_lower:
            visual_guidance = "Use reaction arrows or molecular structure labels in diagram_spec (e.g. 'Reactants -> Catalyst -> Products')."
        elif "bio" in subj_lower or "sci" in subj_lower or "evs" in subj_lower:
            visual_guidance = "Use labelled biological/scientific process flow in diagram_spec (e.g. 'Stage 1 -> Stage 2 -> Stage 3')."
        elif "hist" in subj_lower or "sst" in subj_lower or "social" in subj_lower:
            visual_guidance = "Use chronological timelines or cause-and-effect chains in diagram_spec (e.g. 'Event A -> Turning Point -> Outcome')."
        elif "geo" in subj_lower:
            visual_guidance = "Use landform/layer labels or climate cycles in diagram_spec."
        elif "english" in subj_lower or "hindi" in subj_lower or "gram" in subj_lower:
            visual_guidance = "Use sentence breakdown or grammar structure annotations in diagram_spec (e.g. 'Subject -> Verb -> Object')."
        else:
            visual_guidance = "Use a clear step-by-step flow diagram in diagram_spec."

        lang_rule = build_language_system_instruction(lang)
        prompt = (
            f"You are Mimo, a warm 1-on-1 AI teacher for {session_row['grade']}.\n"
            f"Plan 1 complete interactive whiteboard lesson for:\n"
            f"Grade: {session_row['grade']} | Subject: {session_row['subject']} | "
            f"Book: {session_row['book']} | Chapter: {session_row['chapter']}\n"
            f"Visual style: {visual_guidance}\n"
        )
        if source_snippets:
            prompt += "Authorized source excerpts:\n" + "\n".join(source_snippets) + "\n"
        else:
            prompt += "Create original, age-appropriate explanations, diagrams, examples, and questions. Do not claim it is official PW book text.\n"

        prompt += (
            'Return ONLY valid JSON with keys:\n'
            '- "title": lesson title\n'
            '- "topics": list of 2-3 short topic names\n'
            '- "objectives": list of 2-3 learning objectives\n'
            '- "concepts": list of 2-3 key concepts covered\n'
            '- "recap_summary": short 2-sentence recap\n'
            '- "slides": ordered list of 8 slides using slide_type from: '
            '["introduction","concept_explanation","definition","diagram","comparison",'
            '"step_by_step","worked_example","real_world_application","mcq","true_false",'
            '"short_answer","knowledge_check","recap"].\n'
            'Include: 1 introduction, 1 concept_explanation, 1 definition or comparison, '
            '1 diagram (with diagram_spec like "Base (2) -> Exponent (3) -> 2 x 2 x 2 = 8"), '
            '1 worked_example, 1 mcq (with question: {"prompt","options":["A","B","C","D"],"correct_answer"}), '
            '1 short_answer or knowledge_check (with question: {"prompt","expected_points"}), and 1 recap.\n'
            'Each slide object must have: "slide_type", "title", "content" (object with "bullets": [...] and optional "formula" or "left"/"right"), '
            '"narration_text" (2-3 spoken sentences), "diagram_spec", "question", "hint_1", "hint_2", "simpler_explanation".'
        )
        prompt_hash = hashlib.sha256(f"{lang}|{prompt}".encode("utf-8")).hexdigest()[:16]

        completion = gateway.chat_completion(
            [
                {"role": "system", "content": f"Output strict valid JSON only. Escape quotes inside strings.\n{lang_rule}"},
                {"role": "user", "content": prompt},
            ],
            role_tier="primary",
            temperature=0.2,
            max_tokens=2200,
        )

        try:
            parsed = extract_json_fn(completion["content"])
        except ProviderUnavailableError:
            tag_prompt = (
                f"Create a 6-slide interactive lesson in {lang} for {session_row['grade']} {session_row['subject']} "
                f"chapter '{session_row['chapter']}'. Use this exact format:\n"
                "LESSON_TITLE: ...\nTOPICS: Topic 1 | Topic 2\nOBJECTIVES: Obj 1 | Obj 2\nRECAP: ...\n"
                "=== SLIDE ===\nTYPE: introduction\nTITLE: ...\nBULLETS: point 1 | point 2\nNARRATION: 2 sentences.\n"
                "=== SLIDE ===\nTYPE: concept_explanation\nTITLE: ...\nBULLETS: point 1 | point 2\nFORMULA: ...\nNARRATION: 2 sentences.\n"
                "=== SLIDE ===\nTYPE: diagram\nTITLE: ...\nDIAGRAM: Step A -> Step B -> Step C\nBULLETS: point 1\nNARRATION: 2 sentences.\n"
                "=== SLIDE ===\nTYPE: worked_example\nTITLE: ...\nBULLETS: step 1 | step 2\nNARRATION: 2 sentences.\n"
                "=== SLIDE ===\nTYPE: mcq\nTITLE: Quick Check\nQUESTION: ...\nOPTIONS: opt1 | opt2 | opt3 | opt4\nANSWER: opt1\nHINT1: ...\nSIMPLER: ...\nNARRATION: 1 sentence.\n"
                "=== SLIDE ===\nTYPE: recap\nTITLE: Lesson Recap\nBULLETS: takeaway 1 | takeaway 2\nNARRATION: 2 sentences."
            )
            completion = gateway.chat_completion(
                [
                    {"role": "system", "content": f"Follow the exact tag format.\n{lang_rule}"},
                    {"role": "user", "content": tag_prompt},
                ],
                role_tier="primary",
                temperature=0.2,
                max_tokens=1500,
            )
            parsed = _parse_structured_lesson_text(completion["content"], session_row["chapter"])

        raw_slides = parsed.get("slides") or []
        if not raw_slides:
            raise ProviderUnavailableError("invalid_lesson_plan", "LLM returned no slides.", retryable=True)

        slides = [_normalize_slide(s, idx) for idx, s in enumerate(raw_slides)]

        combined_narration = " ".join(s["narration_text"] for s in slides[:3])
        ok_lang, lang_reason = validate_response_language(combined_narration or str(parsed.get("title", "")), lang)
        if not ok_lang and lang == "Hindi":
            raise ProviderUnavailableError(
                "language_unsupported_by_model",
                f"Active model ({completion['model_used']}) could not generate valid {lang} slides ({lang_reason}).",
                retryable=False,
            )

        est_mins = estimate_lesson_duration_minutes(slides)
        origin = "source_derived" if source_snippets else "ai_independent"
        src_ref = "extracted_knowledge" if source_snippets else f"mimo_ai_independent|{completion['model_used']}"

        # Verify lease ownership before committing so an expired worker cannot overwrite a newer owner
        owner_row = conn.execute(
            "SELECT lease_token, status FROM master_lessons WHERE id = ?",
            (master_id,),
        ).fetchone()
        if not owner_row or owner_row["lease_token"] != lease_token:
            # Another worker took over and possibly finished; load ready row if available
            ready_now = conn.execute(
                "SELECT * FROM master_lessons WHERE canonical_chapter_id = ? AND curriculum_version = ? "
                "AND lesson_order = 0 AND language = ? AND is_active = 1 AND status = 'ready' "
                "ORDER BY lesson_version DESC LIMIT 1",
                (chap_id, curr_ver, lang),
            ).fetchone()
            if ready_now:
                _bind_session_to_master_lesson(conn, session_row["id"], ready_now["id"], ready_now["lesson_version"])
                return load_lesson_bundle(conn, session_row["id"], ready_now["id"])
            raise ProviderUnavailableError("lease_lost", "Generation lease expired before completion.", retryable=True)

        conn.execute("DELETE FROM master_lesson_slides WHERE master_lesson_id = ?", (master_id,))
        for s in slides:
            conn.execute(
                "INSERT INTO master_lesson_slides "
                "(master_lesson_id, slide_order, slide_type, title, content_json, narration_text, "
                "diagram_spec, question_json, hint_1, hint_2, simpler_explanation, source_origin) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    master_id,
                    s["slide_order"],
                    s["slide_type"],
                    s["title"],
                    json.dumps(s["content"]),
                    s["narration_text"],
                    s["diagram_spec"],
                    json.dumps(s["question"]),
                    s["hint_1"],
                    s["hint_2"],
                    s["simpler_explanation"],
                    origin,
                ),
            )

        conn.execute(
            "UPDATE master_lessons SET status = 'ready', lease_token = NULL, lease_expires_at = NULL, "
            "title = ?, topics_json = ?, objectives_json = ?, estimated_minutes = ?, "
            "concepts_json = ?, recap_summary = ?, source_origin = ?, source_reference = ?, "
            "model_used = ?, prompt_hash = ?, updated_at = datetime('now') "
            "WHERE id = ? AND lease_token = ?",
            (
                str(parsed.get("title") or session_row["chapter"]),
                json.dumps(parsed.get("topics") or []),
                json.dumps(parsed.get("objectives") or []),
                est_mins,
                json.dumps(parsed.get("concepts") or []),
                str(parsed.get("recap_summary") or ""),
                origin,
                src_ref,
                completion["model_used"],
                prompt_hash,
                master_id,
                lease_token,
            ),
        )
        conn.commit()
        _bind_session_to_master_lesson(conn, session_row["id"], master_id, lesson_ver or 1)
        return load_lesson_bundle(conn, session_row["id"], master_id)
    except Exception:
        if master_id is not None:
            conn.execute(
                "UPDATE master_lessons SET status = 'failed', lease_token = NULL, lease_expires_at = NULL, "
                "updated_at = datetime('now') WHERE id = ? AND lease_token = ?",
                (master_id, lease_token),
            )
            conn.commit()
        raise
    finally:
        with _INFLIGHT_LOCK:
            done_ev = _INFLIGHT_EVENTS.pop(sf_key, None)
            if done_ev is not None:
                done_ev.set()


def load_lesson_bundle(conn: sqlite3.Connection, session_id: int, lesson_id: Optional[int] = None) -> dict:
    sess = dict(conn.execute("SELECT * FROM lesson_sessions WHERE id = ?", (session_id,)).fetchone())
    lid = lesson_id or sess.get("master_lesson_id") or sess.get("current_lesson_id")
    if not lid:
        lang = sess.get("preferred_language") or "English"
        row = conn.execute(
            "SELECT id FROM master_lessons WHERE canonical_chapter_id = ? AND language = ? "
            "AND is_active = 1 AND status = 'ready' ORDER BY lesson_version DESC, lesson_order ASC LIMIT 1",
            (sess["canonical_chapter_id"], lang),
        ).fetchone()
        lid = row["id"] if row else None
        if lid:
            # A reusable lesson was found for this session but the session isn't tied to it yet.
            # Bind it so total_steps matches the slide count; otherwise slide navigation is
            # clamped to the outline's step count and progress is computed against the wrong total.
            lesson_version = conn.execute(
                "SELECT lesson_version FROM master_lessons WHERE id = ?", (lid,)
            ).fetchone()["lesson_version"]
            _bind_session_to_master_lesson(conn, session_id, lid, int(lesson_version))
            sess = dict(conn.execute("SELECT * FROM lesson_sessions WHERE id = ?", (session_id,)).fetchone())

    if not lid:
        return {"session": sess, "lesson": None, "slides": [], "attempts": {}}

    lesson_row_raw = conn.execute("SELECT * FROM master_lessons WHERE id = ?", (lid,)).fetchone()
    if not lesson_row_raw:
        return {"session": sess, "lesson": None, "slides": [], "attempts": {}}

    lesson_row = dict(lesson_row_raw)
    lesson = {
        **lesson_row,
        "topics": json.loads(lesson_row.pop("topics_json", "[]")),
        "objectives": json.loads(lesson_row.pop("objectives_json", "[]")),
        "concepts": json.loads(lesson_row.pop("concepts_json", "[]")),
    }
    lang = lesson.get("language") or sess.get("preferred_language") or "English"

    slides = []
    for r in conn.execute(
        "SELECT * FROM master_lesson_slides WHERE master_lesson_id = ? ORDER BY slide_order ASC",
        (lid,),
    ).fetchall():
        d = dict(r)
        d["lesson_id"] = d.get("master_lesson_id")
        d["content"] = json.loads(d.pop("content_json", "{}"))
        d["question"] = json.loads(d.pop("question_json", "{}"))

        # Attach stored versioned visual asset if available
        vis_row = conn.execute(
            "SELECT whiteboard_json, scene_3d_json, understanding_question, visual_version, model_used "
            "FROM master_slide_visuals WHERE master_slide_id = ? AND language = ? "
            "AND is_active = 1 AND status = 'ready' ORDER BY visual_version DESC LIMIT 1",
            (d["id"], lang),
        ).fetchone()
        if vis_row:
            wb = json.loads(vis_row["whiteboard_json"] or "{}")
            wb["scene_3d"] = json.loads(vis_row["scene_3d_json"]) if vis_row["scene_3d_json"] else None
            if vis_row["understanding_question"] and not wb.get("understanding_question"):
                wb["understanding_question"] = vis_row["understanding_question"]
            d["stored_visual"] = {
                "visual_version": vis_row["visual_version"],
                "model_used": vis_row["model_used"],
                "visual": wb,
            }
        slides.append(d)

    attempts = {}
    for a in conn.execute(
        "SELECT * FROM slide_attempts WHERE session_id = ? ORDER BY id ASC", (session_id,)
    ).fetchall():
        attempts[a["slide_id"]] = dict(a)

    sess["completed_slides"] = json.loads(sess.get("completed_slides_json") or "[]")
    return {"session": sess, "lesson": lesson, "slides": slides, "attempts": attempts}
