"""Provider-independent AI Teaching Engine with concept-level mastery tracking."""

import json
import re
import sqlite3
from typing import Optional

from mimo_curriculum.language import (
    build_language_system_instruction,
    check_and_clean_repetition,
    detect_language_request,
    is_pure_language_switch,
    validate_response_language,
)
from mimo_curriculum.lesson_planner import generate_and_store_lesson, load_lesson_bundle
from mimo_curriculum.llm_gateway import LLMGateway, ProviderUnavailableError
from mimo_curriculum.retrieval import get_chapter_overview, retrieve_knowledge
from mimo_curriculum.streaks import record_qualifying_streak_activity


def _extract_json_block(text: str) -> dict:
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned)
    if fence:
        cleaned = fence.group(1).strip()
    obj_match = re.search(r"\{[\s\S]*\}", cleaned)
    if obj_match:
        cleaned = obj_match.group(0)
    # Remove trailing commas before } or ]
    cleaned = re.sub(r",\s*([}\]])", r"\1", cleaned)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ProviderUnavailableError(
            "invalid_model_json",
            f"Model output was not valid JSON ({exc.msg}).",
            retryable=True,
        ) from exc


def _update_concept_mastery(
    conn: sqlite3.Connection,
    canonical_chapter_id: int,
    concept_id: int,
    *,
    student_id: int = 1,
    is_correct: Optional[bool] = None,
    used_hint: bool = False,
    student_answer: Optional[str] = None,
    feedback: Optional[str] = None,
) -> dict:
    """Update adaptive concept_progress; never marks 'understood' after 1 single correct answer."""
    row = conn.execute(
        "SELECT * FROM concept_progress WHERE student_id = ? AND canonical_chapter_id = ? AND concept_id = ?",
        (student_id, canonical_chapter_id, concept_id),
    ).fetchone()

    if not row:
        conn.execute(
            "INSERT INTO concept_progress (student_id, canonical_chapter_id, concept_id, status) "
            "VALUES (?, ?, ?, 'introduced')",
            (student_id, canonical_chapter_id, concept_id),
        )
        row = conn.execute(
            "SELECT * FROM concept_progress WHERE student_id = ? AND canonical_chapter_id = ? AND concept_id = ?",
            (student_id, canonical_chapter_id, concept_id),
        ).fetchone()

    attempts = row["attempts_count"]
    correct = row["correct_count"]
    incorrect = row["incorrect_count"]
    hints = row["hints_used"] + (1 if used_hint else 0)
    status = row["status"]

    if is_correct is True:
        attempts += 1
        correct += 1
        # Never mark mastered after a single correct answer; require >= 2 correct checks
        if correct >= 2:
            status = "understood"
        else:
            status = "introduced"
    elif is_correct is False:
        attempts += 1
        incorrect += 1
        status = "needs_revision"
    elif status == "not_started":
        status = "introduced"

    conn.execute(
        "UPDATE concept_progress SET status = ?, attempts_count = ?, correct_count = ?, "
        "incorrect_count = ?, hints_used = ?, "
        "last_student_answer = COALESCE(?, last_student_answer), "
        "last_feedback = COALESCE(?, last_feedback), "
        "updated_at = datetime('now') "
        "WHERE id = ?",
        (status, attempts, correct, incorrect, hints, student_answer, feedback, row["id"]),
    )
    conn.commit()
    return dict(
        conn.execute("SELECT * FROM concept_progress WHERE id = ?", (row["id"],)).fetchone()
    )


class TeachingEngine:
    """Orchestrates step-by-step interactive 1-on-1 lessons and Ask Mimo tutoring."""

    def __init__(self, gateway: Optional[LLMGateway] = None):
        self.gateway = gateway or LLMGateway()

    def _chat_with_language_guard(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        target_language: str = "English",
        role_tier: str = "primary",
        temperature: float = 0.35,
        max_tokens: int = 700,
        history: Optional[list[dict[str, str]]] = None,
    ) -> dict:
        """Enforce target_language in system prompt, pass context, and guard against repetition."""
        hist_msgs = list(history or [])
        lang_rule = build_language_system_instruction(target_language, stronger=False)
        completion = self.gateway.chat_completion(
            [
                {"role": "system", "content": f"{system_prompt}\n\n{lang_rule}"},
                *hist_msgs,
                {"role": "user", "content": user_prompt},
            ],
            role_tier=role_tier,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        ok, reason = validate_response_language(completion["content"], target_language)
        cleaned, needs_retry, rep_reason = check_and_clean_repetition(completion["content"])
        if ok and not needs_retry:
            return {"ok": True, "reason": "ok", **completion, "content": cleaned}

        # Retry once with a stronger system instruction (applies to primary & fallback models)
        stronger_rule = build_language_system_instruction(target_language, stronger=True)
        retry_comp = self.gateway.chat_completion(
            [
                {"role": "system", "content": f"{system_prompt}\n\n{stronger_rule}"},
                *hist_msgs,
                {"role": "user", "content": user_prompt},
            ],
            role_tier=role_tier,
            temperature=max(0.1, temperature - 0.15),
            max_tokens=max_tokens,
        )
        ok2, reason2 = validate_response_language(retry_comp["content"], target_language)
        cleaned2, _, _ = check_and_clean_repetition(retry_comp["content"])
        if ok2:
            return {"ok": True, "reason": "ok_after_retry", **retry_comp, "content": cleaned2}

        return {
            "ok": False,
            "reason": reason2 if not ok2 else rep_reason,
            "model_used": retry_comp["model_used"],
            "content": cleaned2 or retry_comp["content"],
        }

    def ensure_chapter_outline(
        self,
        conn: sqlite3.Connection,
        session_id: int,
    ) -> dict:
        """Load existing chapter concepts or generate a step-by-step outline via LLM."""
        sess = conn.execute("SELECT * FROM lesson_sessions WHERE id = ?", (session_id,)).fetchone()
        if not sess:
            raise ValueError(f"Lesson session {session_id} not found")

        chap_id = sess["canonical_chapter_id"]
        existing = conn.execute(
            "SELECT * FROM chapter_concepts WHERE canonical_chapter_id = ? ORDER BY concept_order ASC",
            (chap_id,),
        ).fetchall()

        if existing:
            return self.get_classroom_state(conn, session_id)

        # Check if source-derived extracted knowledge exists first
        overview = get_chapter_overview(
            conn, sess["grade"], sess["subject"], sess["book"], sess["chapter"], sess["chapter_number"]
        )
        source_snippets = []
        if overview and overview["knowledge"]:
            for k in overview["knowledge"][:8]:
                source_snippets.append(f"[{k['knowledge_type']}] {k['title']}: {k['content']}")

        prompt = (
            f"You are Mimo, a warm, patient 1-on-1 AI teacher for {sess['grade']} students.\n"
            f"Create a step-by-step learning outline of 3 small concepts for:\n"
            f"Grade: {sess['grade']}\nSubject: {sess['subject']}\nBook: {sess['book']}\nChapter: {sess['chapter']}\n"
        )
        if source_snippets:
            prompt += "Authorized source excerpts:\n" + "\n".join(source_snippets) + "\n"
        else:
            prompt += (
                "Note: Do NOT copy or claim official PW book text. Create original age-appropriate "
                "educational explanations, everyday examples, and a simple text diagram.\n"
            )
        lang = sess["preferred_language"] if "preferred_language" in sess.keys() and sess["preferred_language"] else "English"
        prompt += (
            'Return ONLY valid JSON with key "concepts": a list of 3 objects, each with keys: '
            '"title", "explanation", "everyday_example", "visual_diagram_data", '
            '"check_question", "expected_answer_points", "hint_1", "hint_2", '
            '"simpler_explanation", "simpler_example". '
            f'Write all student-facing text values in {lang}.'
        )

        lang_rule = build_language_system_instruction(lang)
        completion = self.gateway.chat_completion(
            [
                {"role": "system", "content": f"Output valid JSON only. Escape all double quotes inside strings.\n{lang_rule}"},
                {"role": "user", "content": prompt},
            ],
            role_tier="primary",
            temperature=0.15,
            max_tokens=1500,
        )
        try:
            parsed = _extract_json_block(completion["content"])
        except ProviderUnavailableError:
            # Retry once with a simpler 2-concept request for smaller models
            retry_prompt = (
                f"Create 2 short teaching concepts for {sess['grade']} {sess['subject']} chapter '{sess['chapter']}'. "
                'Return valid JSON: {"concepts":[{"title":"...","explanation":"...","everyday_example":"...",'
                '"visual_diagram_data":"...","check_question":"...","expected_answer_points":"...",'
                '"hint_1":"...","hint_2":"...","simpler_explanation":"...","simpler_example":"..."}]}'
            )
            completion = self.gateway.chat_completion(
                [
                    {"role": "system", "content": "Return strict valid JSON only. Do not use unescaped quotes."},
                    {"role": "user", "content": retry_prompt},
                ],
                role_tier="primary",
                temperature=0.1,
                max_tokens=1200,
            )
            parsed = _extract_json_block(completion["content"])
        concepts = parsed.get("concepts") or []
        if not concepts:
            raise ProviderUnavailableError("invalid_outline", "LLM returned no concepts.", retryable=True)

        origin = "source_derived" if source_snippets else "ai_independent"
        src_ref = "extracted_knowledge" if source_snippets else f"mimo_ai_independent|{completion['model_used']}"

        for idx, c in enumerate(concepts):
            conn.execute(
                "INSERT OR IGNORE INTO chapter_concepts "
                "(canonical_chapter_id, concept_order, title, explanation, everyday_example, "
                "visual_diagram_type, visual_diagram_data, check_question, expected_answer_points, "
                "hint_1, hint_2, simpler_explanation, simpler_example, source_origin, source_reference) "
                "VALUES (?, ?, ?, ?, ?, 'diagram', ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    chap_id,
                    idx,
                    str(c.get("title", f"Concept {idx + 1}")),
                    str(c.get("explanation", "")),
                    str(c.get("everyday_example", "")),
                    str(c.get("visual_diagram_data", "")),
                    str(c.get("check_question", "")),
                    str(c.get("expected_answer_points", "")),
                    str(c.get("hint_1", "")),
                    str(c.get("hint_2", "")),
                    str(c.get("simpler_explanation", "")),
                    str(c.get("simpler_example", "")),
                    origin,
                    src_ref,
                ),
            )

        conn.execute(
            "UPDATE lesson_sessions SET total_steps = ?, updated_at = datetime('now') WHERE id = ?",
            (len(concepts), session_id),
        )
        conn.commit()
        return self.get_classroom_state(conn, session_id)

    def get_classroom_state(self, conn: sqlite3.Connection, session_id: int) -> dict:
        sess = dict(conn.execute("SELECT * FROM lesson_sessions WHERE id = ?", (session_id,)).fetchone())
        chap_id = sess["canonical_chapter_id"]
        concepts = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM chapter_concepts WHERE canonical_chapter_id = ? ORDER BY concept_order ASC",
                (chap_id,),
            ).fetchall()
        ]
        student_id = sess["student_id"] if "student_id" in sess.keys() and sess["student_id"] else 1
        progress_rows = {
            r["concept_id"]: dict(r)
            for r in conn.execute(
                "SELECT * FROM concept_progress WHERE student_id = ? AND canonical_chapter_id = ?",
                (student_id, chap_id),
            ).fetchall()
        }
        if concepts:
            cur_idx = min(sess["current_step_index"], len(concepts) - 1)
            cur_concept = concepts[cur_idx]
            if cur_concept["id"] not in progress_rows:
                progress_rows[cur_concept["id"]] = _update_concept_mastery(
                    conn, chap_id, cur_concept["id"], student_id=student_id
                )

        interactions = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM lesson_interactions WHERE session_id = ? ORDER BY id ASC",
                (session_id,),
            ).fetchall()
        ]
        return {
            "session": sess,
            "concepts": concepts,
            "concept_progress": progress_rows,
            "interactions": interactions,
        }

    def evaluate_student_answer(
        self,
        conn: sqlite3.Connection,
        session_id: int,
        concept_id: int,
        student_answer: str,
    ) -> dict:
        sess = conn.execute("SELECT * FROM lesson_sessions WHERE id = ?", (session_id,)).fetchone()
        concept = conn.execute("SELECT * FROM chapter_concepts WHERE id = ?", (concept_id,)).fetchone()
        if not sess or not concept:
            raise ValueError("Invalid session or concept")

        conn.execute(
            "INSERT INTO lesson_interactions (session_id, concept_id, role, interaction_type, content) "
            "VALUES (?, ?, 'student', 'answer', ?)",
            (session_id, concept_id, student_answer),
        )

        prompt = (
            f"Grade: {sess['grade']} | Concept: {concept['title']}\n"
            f"Question asked: {concept['check_question']}\n"
            f"Expected points: {concept['expected_answer_points']}\n"
            f"Student's answer: {student_answer}\n"
            'Evaluate constructively without giving away the full answer if wrong. Return ONLY JSON: '
            '{"is_correct": true/false, "feedback": "short encouraging feedback", "suggest_simpler": true/false}'
        )
        lang = sess["preferred_language"] if "preferred_language" in sess.keys() and sess["preferred_language"] else "English"
        lang_rule = build_language_system_instruction(lang)
        completion = self.gateway.chat_completion(
            [
                {"role": "system", "content": f"You are Mimo, a supportive teacher. Output strict valid single-line JSON only.\n{lang_rule}"},
                {"role": "user", "content": prompt},
            ],
            role_tier="lightweight",
            temperature=0.1,
            max_tokens=350,
        )
        try:
            eval_json = _extract_json_block(completion["content"])
        except ProviderUnavailableError:
            raw_txt = completion["content"]
            corr_m = re.search(r'"is_correct"\s*:\s*(true|false)', raw_txt, re.IGNORECASE)
            fb_m = re.search(r'"feedback"\s*:\s*"([^"]+)', raw_txt)
            if not corr_m:
                raise
            eval_json = {
                "is_correct": corr_m.group(1).lower() == "true",
                "feedback": fb_m.group(1).strip() if fb_m else "Good effort! Let's review this concept together.",
                "suggest_simpler": corr_m.group(1).lower() != "true",
            }
        is_correct = bool(eval_json.get("is_correct"))
        feedback = str(eval_json.get("feedback") or "Thank you for trying!")

        student_id = sess["student_id"] if "student_id" in sess.keys() and sess["student_id"] else 1
        prog = _update_concept_mastery(
            conn,
            sess["canonical_chapter_id"],
            concept_id,
            student_id=student_id,
            is_correct=is_correct,
            student_answer=student_answer,
            feedback=feedback,
        )
        conn.execute(
            "INSERT INTO lesson_interactions (session_id, concept_id, role, interaction_type, content, is_correct) "
            "VALUES (?, ?, 'mimo', 'evaluation', ?, ?)",
            (session_id, concept_id, feedback, 1 if is_correct else 0),
        )
        conn.commit()
        return {
            "is_correct": is_correct,
            "feedback": feedback,
            "suggest_simpler": bool(eval_json.get("suggest_simpler", not is_correct)),
            "concept_progress": prog,
        }

    def request_hint(self, conn: sqlite3.Connection, session_id: int, concept_id: int) -> dict:
        sess = conn.execute("SELECT * FROM lesson_sessions WHERE id = ?", (session_id,)).fetchone()
        concept = conn.execute("SELECT * FROM chapter_concepts WHERE id = ?", (concept_id,)).fetchone()
        if not sess or not concept:
            raise ValueError("Invalid session or concept")

        student_id = sess["student_id"] if "student_id" in sess.keys() and sess["student_id"] else 1
        prog = _update_concept_mastery(
            conn, sess["canonical_chapter_id"], concept_id, student_id=student_id, used_hint=True
        )
        hint_text = concept["hint_1"] if prog["hints_used"] <= 1 else (concept["hint_2"] or concept["hint_1"])
        conn.execute(
            "INSERT INTO lesson_interactions (session_id, concept_id, role, interaction_type, content) "
            "VALUES (?, ?, 'mimo', 'hint', ?)",
            (session_id, concept_id, hint_text),
        )
        conn.commit()
        return {"hint": hint_text, "concept_progress": prog}

    def request_simpler_explanation(self, conn: sqlite3.Connection, session_id: int, concept_id: int) -> dict:
        concept = conn.execute("SELECT * FROM chapter_concepts WHERE id = ?", (concept_id,)).fetchone()
        if not concept:
            raise ValueError("Concept not found")
        text = f"{concept['simpler_explanation']}\n\nEasier example: {concept['simpler_example']}".strip()
        conn.execute(
            "INSERT INTO lesson_interactions (session_id, concept_id, role, interaction_type, content) "
            "VALUES (?, ?, 'mimo', 'simpler', ?)",
            (session_id, concept_id, text),
        )
        conn.commit()
        return {
            "simpler_explanation": concept["simpler_explanation"],
            "simpler_example": concept["simpler_example"],
        }

    def complete_lesson(self, conn: sqlite3.Connection, session_id: int) -> dict:
        sess = conn.execute("SELECT * FROM lesson_sessions WHERE id = ?", (session_id,)).fetchone()
        if not sess:
            raise ValueError("Session not found")
        conn.execute(
            "UPDATE lesson_sessions SET status = 'completed', progress_percent = 100, "
            "completed_at = datetime('now'), updated_at = datetime('now') WHERE id = ?",
            (session_id,),
        )
        conn.commit()
        student_id = sess["student_id"] if "student_id" in sess.keys() and sess["student_id"] else 1
        streak_info = record_qualifying_streak_activity(
            conn, "completed_lesson", reference_id=session_id, student_id=student_id
        )
        needs_rev = [
            dict(r)
            for r in conn.execute(
                "SELECT c.title, p.attempts_count, p.correct_count, p.incorrect_count "
                "FROM concept_progress p JOIN chapter_concepts c ON c.id = p.concept_id "
                "WHERE p.student_id = ? AND p.canonical_chapter_id = ? AND p.status = 'needs_revision'",
                (student_id, sess["canonical_chapter_id"]),
            ).fetchall()
        ]
        return {
            "session": dict(conn.execute("SELECT * FROM lesson_sessions WHERE id = ?", (session_id,)).fetchone()),
            "streak": streak_info,
            "needs_revision": needs_rev,
        }

    def answer_tutor_question(
        self,
        conn: sqlite3.Connection,
        *,
        question: str,
        grade: Optional[str] = None,
        subject: Optional[str] = None,
        book: Optional[str] = None,
        chapter: Optional[str] = None,
        concept_title: Optional[str] = None,
        attachment_name: Optional[str] = None,
        preferred_language: Optional[str] = None,
        session_id: Optional[int] = None,
        conversation_id: Optional[int] = None,
    ) -> dict:
        """Answer Ask Mimo / Classroom interruption with enforced, persisted language."""
        # Resolve active language: explicit request param > stored session/conversation > English
        active_lang = (preferred_language or "").strip()
        if not active_lang:
            active_lang = "English"
            if session_id is not None:
                s_row = conn.execute(
                    "SELECT preferred_language FROM lesson_sessions WHERE id = ?", (session_id,)
                ).fetchone()
                if s_row and s_row["preferred_language"]:
                    active_lang = s_row["preferred_language"]
            elif conversation_id is not None:
                c_row = conn.execute(
                    "SELECT preferred_language FROM chat_conversations WHERE id = ?", (conversation_id,)
                ).fetchone()
                if c_row and c_row["preferred_language"]:
                    active_lang = c_row["preferred_language"]
        elif conversation_id is not None:
            conn.execute(
                "UPDATE chat_conversations SET preferred_language = ?, updated_at = datetime('now') WHERE id = ?",
                (active_lang, conversation_id),
            )
            conn.commit()

        detected = detect_language_request(question)
        # Do not let Devanagari auto-detection overwrite an explicit Devanagari language like Marathi
        if detected and not (
            (preferred_language or "").strip() == "Marathi"
            and detected == "Hindi"
            and "hindi" not in (question or "").lower()
        ):
            active_lang = detected
            if session_id is not None:
                conn.execute(
                    "UPDATE lesson_sessions SET preferred_language = ?, updated_at = datetime('now') WHERE id = ?",
                    (active_lang, session_id),
                )
            if conversation_id is not None:
                conn.execute(
                    "UPDATE chat_conversations SET preferred_language = ?, updated_at = datetime('now') WHERE id = ?",
                    (active_lang, conversation_id),
                )
            conn.commit()

        if attachment_name:
            return {
                "reply": (
                    f"I received your attachment ({attachment_name}), but image/PDF text extraction "
                    "is not enabled on the backend yet. Please type or paste the question text so I can help you step by step."
                ),
                "response_kind": "attachment_extraction_unavailable",
                "sources": [],
                "model_used": None,
                "preferred_language": active_lang,
            }

        hits = retrieve_knowledge(
            conn, grade=grade, subject=subject, book=book, chapter=chapter, question=question, limit=5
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

        context_lines = [
            f"Student grade: {grade or 'General'}",
            f"Active tutoring language: {active_lang}",
        ]
        if subject:
            context_lines.append(f"Subject: {subject}")
        if chapter:
            context_lines.append(f"Chapter: {chapter}")
        if concept_title:
            context_lines.append(f"Current concept: {concept_title}")
        if hits:
            context_lines.append(
                "Verified curriculum excerpts:\n"
                + "\n".join(f"- {h['title']}: {h['content']}" for h in hits)
            )

        # Load recent conversation context so Mimo answers naturally without repeating openings
        history_msgs: list[dict[str, str]] = []
        if conversation_id is not None:
            hist_rows = conn.execute(
                "SELECT role, content FROM chat_messages WHERE conversation_id = ? ORDER BY id DESC LIMIT 4",
                (conversation_id,),
            ).fetchall()
            for r in reversed(hist_rows):
                role_name = "user" if r["role"] == "student" else "assistant"
                if (r["content"] or "").strip():
                    history_msgs.append({"role": role_name, "content": r["content"].strip()})
        elif session_id is not None:
            hist_rows = conn.execute(
                "SELECT role, content FROM lesson_interactions WHERE session_id = ? AND interaction_type IN ('tutor_q', 'tutor_a') ORDER BY id DESC LIMIT 4",
                (session_id,),
            ).fetchall()
            for r in reversed(hist_rows):
                role_name = "user" if r["role"] == "student" else "assistant"
                if (r["content"] or "").strip():
                    history_msgs.append({"role": role_name, "content": r["content"].strip()})

        system_prompt = (
            "You are Mimo, a warm, engaging 1-on-1 AI teacher. Explain at the student's grade level using "
            "conversational language, clear steps, and everyday examples or analogies. "
            "Answer the student's actual question directly instead of repeatedly offering help or asking which language they prefer. "
            "Never claim independently generated explanations are official PW book text."
        )
        if is_pure_language_switch(question):
            user_prompt = (
                "\n".join(context_lines)
                + f"\n\nThe student requested to switch language ({question}). "
                f"Greet them warmly in 1 short sentence in {active_lang} and invite them to ask their first question about this topic."
            )
        else:
            user_prompt = "\n".join(context_lines) + f"\n\nStudent message: {question}"

        guarded = self._chat_with_language_guard(
            system_prompt,
            user_prompt,
            target_language=active_lang,
            role_tier="primary",
            max_tokens=700,
            history=history_msgs,
        )

        if not guarded["ok"]:
            return {
                "reply": (
                    f"Language limitation: The active model ({guarded['model_used']}) could not reliably "
                    f"respond in {active_lang} (validation failed: {guarded['reason']}). "
                    "Mimo will not display an Arabic or wrong-language response. "
                    "Please switch to a model that supports "
                    f"{active_lang} or say 'in English' to continue in English."
                ),
                "response_kind": "language_unsupported_by_model",
                "sources": sources,
                "model_used": guarded["model_used"],
                "preferred_language": active_lang,
            }

        return {
            "reply": guarded["content"],
            "response_kind": "source_derived" if hits else "ai_independent",
            "sources": sources,
            "model_used": guarded["model_used"],
            "preferred_language": active_lang,
        }

    def get_slide_classroom_state(self, conn: sqlite3.Connection, session_id: int) -> dict:
        return load_lesson_bundle(conn, session_id)

    def ensure_slide_lesson(self, conn: sqlite3.Connection, session_id: int) -> dict:
        sess = conn.execute("SELECT * FROM lesson_sessions WHERE id = ?", (session_id,)).fetchone()
        if not sess:
            raise ValueError(f"Lesson session {session_id} not found")
        return generate_and_store_lesson(conn, self.gateway, sess, _extract_json_block)

    def advance_slide(
        self,
        conn: sqlite3.Connection,
        session_id: int,
        slide_index: int,
        *,
        mark_completed_slide_id: Optional[int] = None,
        narration_enabled: Optional[int] = None,
    ) -> dict:
        sess = conn.execute("SELECT * FROM lesson_sessions WHERE id = ?", (session_id,)).fetchone()
        if not sess:
            raise ValueError("Session not found")
        completed = json.loads(sess["completed_slides_json"] or "[]")
        if mark_completed_slide_id and mark_completed_slide_id not in completed:
            completed.append(mark_completed_slide_id)
        total = max(1, sess["total_steps"])
        clamped = max(0, min(slide_index, total - 1))
        progress = min(100, max(sess["progress_percent"], int(round((len(completed) / total) * 100))))
        narr = sess["narration_enabled"] if narration_enabled is None else int(bool(narration_enabled))

        conn.execute(
            "UPDATE lesson_sessions SET current_slide_index = ?, current_step_index = ?, "
            "completed_slides_json = ?, progress_percent = ?, narration_enabled = ?, "
            "last_active_at = datetime('now'), updated_at = datetime('now') WHERE id = ?",
            (clamped, clamped, json.dumps(completed), progress, narr, session_id),
        )
        conn.commit()
        return load_lesson_bundle(conn, session_id)

    def evaluate_slide_answer(
        self,
        conn: sqlite3.Connection,
        session_id: int,
        slide_id: int,
        student_answer: str,
    ) -> dict:
        sess = conn.execute("SELECT * FROM lesson_sessions WHERE id = ?", (session_id,)).fetchone()
        slide = conn.execute("SELECT * FROM master_lesson_slides WHERE id = ?", (slide_id,)).fetchone()
        if not slide:
            slide = conn.execute("SELECT * FROM lesson_slides WHERE id = ?", (slide_id,)).fetchone()
        if not sess or not slide:
            raise ValueError("Invalid session or slide")

        q = json.loads(slide["question_json"] or "{}")
        stype = slide["slide_type"]
        lang = sess["preferred_language"] or "English"

        if stype in ("mcq", "true_false") and q.get("correct_answer") is not None:
            expected = str(q["correct_answer"]).strip().lower()
            given = student_answer.strip().lower()
            is_correct = given == expected or given.startswith(expected + " ")
            if is_correct:
                feedback = f"Correct! {slide['narration_text'] or 'Great understanding.'}"
            else:
                feedback = (
                    f"Not quite yet. {slide['hint_1'] or 'Take another look at the concept and try again!'}"
                )
            suggest_simpler = not is_correct
        else:
            prompt = (
                f"Grade: {sess['grade']} | Slide: {slide['title']}\n"
                f"Question: {q.get('prompt', slide['title'])}\n"
                f"Expected points: {q.get('expected_points', '')}\n"
                f"Student answer: {student_answer}\n"
                'Evaluate constructively. If wrong, give a gentle hint without revealing the full solution. '
                'Return ONLY JSON: {"is_correct": true/false, "feedback": "short encouraging feedback", "suggest_simpler": true/false}'
            )
            guarded = self._chat_with_language_guard(
                "You are Mimo, a supportive 1-on-1 teacher. Output strict valid JSON only.",
                prompt,
                target_language=lang,
                role_tier="lightweight",
                temperature=0.1,
                max_tokens=350,
            )
            try:
                ev = _extract_json_block(guarded["content"])
                is_correct = bool(ev.get("is_correct"))
                feedback = str(ev.get("feedback") or "Thank you for your answer!")
                suggest_simpler = bool(ev.get("suggest_simpler", not is_correct))
            except ProviderUnavailableError:
                is_correct = False
                feedback = slide["hint_1"] or "Good try! Let's review the key idea and try once more."
                suggest_simpler = True

        prev = conn.execute(
            "SELECT hints_used FROM slide_attempts WHERE session_id = ? AND slide_id = ? ORDER BY id DESC LIMIT 1",
            (session_id, slide_id),
        ).fetchone()
        hints_used = prev["hints_used"] if prev else 0

        conn.execute(
            "INSERT INTO slide_attempts (session_id, slide_id, student_answer, is_correct, feedback, hints_used) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (session_id, slide_id, student_answer, 1 if is_correct else 0, feedback, hints_used),
        )
        completed = json.loads(sess["completed_slides_json"] or "[]")
        if is_correct and slide_id not in completed:
            completed.append(slide_id)
            total = max(1, sess["total_steps"])
            progress = min(100, int(round((len(completed) / total) * 100)))
            conn.execute(
                "UPDATE lesson_sessions SET completed_slides_json = ?, progress_percent = ?, updated_at = datetime('now') WHERE id = ?",
                (json.dumps(completed), progress, session_id),
            )
        conn.commit()
        return {
            "is_correct": is_correct,
            "feedback": feedback,
            "suggest_simpler": suggest_simpler,
            "completed_slides": completed,
        }

    def request_slide_hint(self, conn: sqlite3.Connection, session_id: int, slide_id: int) -> dict:
        slide = conn.execute("SELECT * FROM master_lesson_slides WHERE id = ?", (slide_id,)).fetchone()
        if not slide:
            slide = conn.execute("SELECT * FROM lesson_slides WHERE id = ?", (slide_id,)).fetchone()
        if not slide:
            raise ValueError("Slide not found")
        prev = conn.execute(
            "SELECT id, hints_used FROM slide_attempts WHERE session_id = ? AND slide_id = ? ORDER BY id DESC LIMIT 1",
            (session_id, slide_id),
        ).fetchone()
        hints_used = (prev["hints_used"] if prev else 0) + 1
        hint_text = slide["hint_1"] if hints_used <= 1 else (slide["hint_2"] or slide["hint_1"])
        if prev:
            conn.execute("UPDATE slide_attempts SET hints_used = ? WHERE id = ?", (hints_used, prev["id"]))
        else:
            conn.execute(
                "INSERT INTO slide_attempts (session_id, slide_id, student_answer, is_correct, feedback, hints_used) "
                "VALUES (?, ?, '', 0, ?, ?)",
                (session_id, slide_id, hint_text, hints_used),
            )
        conn.commit()
        return {"hint": hint_text or "Break the problem into smaller steps and check the example slide.", "hints_used": hints_used}
