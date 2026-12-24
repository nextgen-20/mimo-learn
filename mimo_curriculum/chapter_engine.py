"""Mimo 2.0 Chapter-wise Adaptive Visual Teaching Engine."""

import hashlib
import json
import sqlite3
import threading
from typing import Optional

from mimo_curriculum.language import build_language_system_instruction
from mimo_curriculum.llm_gateway import LLMGateway, ProviderUnavailableError
from mimo_curriculum.retrieval import get_chapter_overview
from mimo_curriculum.scene_generator import build_subject_scene_3d, select_teaching_medium
from mimo_curriculum.streaks import record_qualifying_streak_activity
from mimo_curriculum.teaching_engine import _extract_json_block

_JOURNEY_LOCK = threading.Lock()
_JOURNEY_EVENTS: dict[tuple, threading.Event] = {}


def _get_or_init_progress(
    conn: sqlite3.Connection,
    student_id: int,
    canonical_chapter_id: int,
    journey_id: int,
) -> dict:
    row = conn.execute(
        "SELECT * FROM student_chapter_progress WHERE student_id = ? AND canonical_chapter_id = ?",
        (student_id, canonical_chapter_id),
    ).fetchone()
    if not row:
        conn.execute(
            "INSERT INTO student_chapter_progress (student_id, canonical_chapter_id, journey_id, current_stage, current_topic_index) "
            "VALUES (?, ?, ?, 'intro', 0)",
            (student_id, canonical_chapter_id, journey_id),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM student_chapter_progress WHERE student_id = ? AND canonical_chapter_id = ?",
            (student_id, canonical_chapter_id),
        ).fetchone()
    d = dict(row)
    d["completed_topics"] = json.loads(d.pop("completed_topics_json", "[]"))
    d["topic_scores"] = json.loads(d.pop("topic_scores_json", "{}"))
    d["weak_topics"] = json.loads(d.pop("weak_topics_json", "[]"))
    return d


def _enrich_journey_visuals(journey_data: dict, subject: str, chapter: str) -> dict:
    """Attach intelligent teaching medium and timed 3D scene ONLY when genuinely helpful."""
    topics = journey_data.get("topics") or []
    for t_idx, topic in enumerate(topics):
        t_title = str(topic.get("title") or f"Topic {t_idx + 1}")
        concepts = topic.get("concepts") or []
        for c in concepts:
            c_title = str(c.get("title") or t_title)
            expl = str(c.get("explanation") or "")
            med = select_teaching_medium(subject, chapter, f"{t_title} {c_title}", expl)
            c["visual_medium"] = med["medium"]
            c["medium_reason"] = med["reason"]
            c["duration_sec"] = med["duration_sec"]
            if med["needs_3d"]:
                c["scene_3d"] = build_subject_scene_3d(subject, chapter, f"{t_title} {c_title}")
                if not c["scene_3d"]:
                    c["visual_medium"] = "2d_diagram"
            else:
                c["scene_3d"] = None
            if not c.get("narration_segments"):
                c["narration_segments"] = [
                    {
                        "caption": expl or f"Let's explore {c_title}.",
                        "highlighted_terms": [c_title],
                        "duration_sec": med["duration_sec"],
                    }
                ]
    return journey_data


def _parse_tag_journey_fallback(text: str, chapter: str) -> dict:
    """Fallback parser for smaller 7B models when strict nested JSON fails."""
    intro_about = f"Explore the core ideas of {chapter}."
    why_learn = f"Understanding {chapter} helps connect classroom concepts to everyday life."
    topics: list[dict] = []
    cur_topic: Optional[dict] = None

    for ln in text.splitlines():
        s = ln.strip()
        if not s or ":" not in s:
            continue
        k, v = s.split(":", 1)
        key = k.strip().upper()
        val = v.strip()
        if not val:
            continue
        if key == "ABOUT":
            intro_about = val
        elif key == "WHY":
            why_learn = val
        elif key == "TOPIC":
            cur_topic = {
                "topic_order": len(topics),
                "title": val,
                "opening_question": f"Have you ever noticed how {val} works around us?",
                "concepts": [],
                "quiz": [],
            }
            topics.append(cur_topic)
        elif key == "CONCEPT" and cur_topic is not None:
            cur_topic["concepts"].append({
                "title": val,
                "explanation": f"{val} is a key part of {cur_topic['title']}.",
                "real_world_example": f"Everyday example of {val}.",
                "diagram_nodes": [cur_topic["title"], val],
                "understanding_check": {
                    "prompt": f"In one sentence, what does {val} mean?",
                    "expected_points": val,
                },
            })
        elif key == "EXPLANATION" and cur_topic is not None and cur_topic["concepts"]:
            cur_topic["concepts"][-1]["explanation"] = val
        elif key == "EXAMPLE" and cur_topic is not None and cur_topic["concepts"]:
            cur_topic["concepts"][-1]["real_world_example"] = val
        elif key == "QUIZ_Q" and cur_topic is not None:
            cur_topic["quiz"].append({
                "question_type": "true_false",
                "prompt": val,
                "options": ["True", "False"],
                "correct_answer": "True",
                "explanation": f"This statement summarizes {cur_topic['title']}.",
                "difficulty": "medium",
            })

    if not topics:
        raise ProviderUnavailableError("invalid_journey", "Model returned no structured topics.", retryable=True)

    for t in topics:
        if not t["concepts"]:
            t["concepts"].append({
                "title": t["title"],
                "explanation": f"Key concepts of {t['title']}.",
                "real_world_example": f"Real-world application of {t['title']}.",
                "diagram_nodes": [chapter, t["title"]],
                "understanding_check": {"prompt": f"What is {t['title']}?", "expected_points": t["title"]},
            })
        if not t["quiz"]:
            t["quiz"].append({
                "question_type": "true_false",
                "prompt": f"{t['title']} is an important topic in {chapter}.",
                "options": ["True", "False"],
                "correct_answer": "True",
                "explanation": f"{t['title']} is covered in {chapter}.",
                "difficulty": "easy",
            })

    assessment = [
        {
            "topic_index": idx,
            "question_type": "short_answer",
            "prompt": f"Explain the main idea of {t['title']}.",
            "expected_points": t["title"],
            "explanation": f"Covers {t['title']} from {chapter}.",
            "difficulty": "medium",
        }
        for idx, t in enumerate(topics[:4])
    ]

    return {
        "intro": {
            "what_about": intro_about,
            "why_learn": why_learn,
            "outcomes": [t["title"] for t in topics[:3]],
            "real_world_connection": f"See how {chapter} applies in daily life.",
            "narration": f"{intro_about} {why_learn}",
        },
        "topics": topics,
        "revision": {
            "summary": f"You completed {len(topics)} topics in {chapter}.",
            "key_definitions": [t["title"] for t in topics],
            "key_formulas": [],
        },
        "assessment": assessment,
    }


def ensure_chapter_journey(
    conn: sqlite3.Connection,
    gateway: LLMGateway,
    *,
    student_id: int,
    session_id: int,
) -> dict:
    """Load or lazily generate a reusable, versioned Chapter Journey + student progress."""
    sess = conn.execute("SELECT * FROM lesson_sessions WHERE id = ?", (session_id,)).fetchone()
    if not sess:
        raise ValueError(f"Lesson session {session_id} not found")

    chap_id = int(sess["canonical_chapter_id"])
    lang = (sess["preferred_language"] if "preferred_language" in sess.keys() and sess["preferred_language"] else "English")
    curr_row = conn.execute("SELECT curriculum_version FROM canonical_chapters WHERE id = ?", (chap_id,)).fetchone()
    curr_ver = int(curr_row["curriculum_version"]) if curr_row and curr_row["curriculum_version"] else 1

    existing = conn.execute(
        "SELECT * FROM chapter_journeys WHERE canonical_chapter_id = ? AND curriculum_version = ? "
        "AND language = ? AND is_active = 1 AND status = 'ready' ORDER BY journey_version DESC LIMIT 1",
        (chap_id, curr_ver, lang),
    ).fetchone()

    if existing:
        prog = _get_or_init_progress(conn, student_id, chap_id, int(existing["id"]))
        return {
            "journey": {
                "id": existing["id"],
                "canonical_chapter_id": chap_id,
                "curriculum_version": curr_ver,
                "journey_version": existing["journey_version"],
                "language": lang,
                "model_used": existing["model_used"],
                "intro": json.loads(existing["intro_json"]),
                "topics": json.loads(existing["topics_json"]),
                "revision": json.loads(existing["revision_json"]),
                "assessment": json.loads(existing["assessment_json"]),
            },
            "progress": prog,
        }

    # Singleflight per (chap_id, curr_ver, lang)
    sf_key = (chap_id, curr_ver, lang)
    is_leader = False
    with _JOURNEY_LOCK:
        ev = _JOURNEY_EVENTS.get(sf_key)
        if ev is None:
            ev = threading.Event()
            _JOURNEY_EVENTS[sf_key] = ev
            is_leader = True

    if not is_leader:
        ev.wait(timeout=60)
        row_after = conn.execute(
            "SELECT * FROM chapter_journeys WHERE canonical_chapter_id = ? AND curriculum_version = ? "
            "AND language = ? AND is_active = 1 AND status = 'ready' ORDER BY journey_version DESC LIMIT 1",
            (chap_id, curr_ver, lang),
        ).fetchone()
        if row_after:
            prog = _get_or_init_progress(conn, student_id, chap_id, int(row_after["id"]))
            return {
                "journey": {
                    "id": row_after["id"],
                    "canonical_chapter_id": chap_id,
                    "curriculum_version": curr_ver,
                    "journey_version": row_after["journey_version"],
                    "language": lang,
                    "model_used": row_after["model_used"],
                    "intro": json.loads(row_after["intro_json"]),
                    "topics": json.loads(row_after["topics_json"]),
                    "revision": json.loads(row_after["revision_json"]),
                    "assessment": json.loads(row_after["assessment_json"]),
                },
                "progress": prog,
            }
        raise ProviderUnavailableError("journey_failed", "Concurrent chapter journey generation failed.", retryable=True)

    try:
        overview = get_chapter_overview(
            conn, sess["grade"], sess["subject"], sess["book"], sess["chapter"], sess["chapter_number"]
        )
        source_snippets = []
        if overview and overview["knowledge"]:
            for k in overview["knowledge"][:6]:
                source_snippets.append(f"[{k['knowledge_type']}] {k['title']}: {k['content']}")

        lang_rule = build_language_system_instruction(lang)
        prompt = (
            f"You are Mimo 2.0, an adaptive 1-on-1 teacher for {sess['grade']}.\n"
            f"Create a structured chapter journey for:\n"
            f"Subject: {sess['subject']} | Book: {sess['book']} | Chapter: {sess['chapter']}\n"
        )
        if source_snippets:
            prompt += "Authorized textbook excerpts:\n" + "\n".join(source_snippets) + "\n"
        else:
            prompt += "Create original, scientifically accurate explanations and everyday examples. Do not claim it is official PW book text.\n"

        prompt += (
            'Return ONLY valid JSON with:\n'
            '- "intro": {"what_about":"...","why_learn":"...","outcomes":["..."],"real_world_connection":"...","narration":"2 engaging sentences"}\n'
            '- "topics": list of 2-3 ordered textbook topics, each with:\n'
            '  {"topic_order":0,"title":"...","opening_question":"...","concepts":[{"title":"...","explanation":"2 concise sentences","real_world_example":"...","diagram_nodes":["Step 1","Step 2"],"understanding_check":{"prompt":"...","expected_points":"..."}}],"quiz":[{"question_type":"mcq","prompt":"...","options":["A","B","C","D"],"correct_answer":"A","explanation":"why A is right","difficulty":"medium"},{"question_type":"true_false","prompt":"...","options":["True","False"],"correct_answer":"True","explanation":"...","difficulty":"easy"}]}\n'
            '- "revision": {"summary":"...","key_definitions":["..."],"key_formulas":["..."]}\n'
            '- "assessment": 3 mixed questions (mcq, true_false, short_answer) each with "topic_index" (0..n-1), "question_type", "prompt", "options" (if mcq/tf), "correct_answer" or "expected_points", "explanation".\n'
            f'Write all student-facing text in {lang}.'
        )

        completion = gateway.chat_completion(
            [
                {"role": "system", "content": f"Output strict valid JSON only.\n{lang_rule}"},
                {"role": "user", "content": prompt},
            ],
            role_tier="primary",
            temperature=0.2,
            max_tokens=2400,
        )

        try:
            parsed = _extract_json_block(completion["content"])
            if not parsed.get("topics"):
                raise ProviderUnavailableError("invalid_journey", "Missing topics in JSON", retryable=True)
        except ProviderUnavailableError:
            tag_prompt = (
                f"Create a 2-topic chapter plan in {lang} for {sess['grade']} {sess['subject']} '{sess['chapter']}'.\n"
                "Use ONLY these line prefixes:\n"
                "ABOUT: ...\nWHY: ...\nTOPIC: Topic 1\nCONCEPT: Concept 1\nEXPLANATION: ...\nEXAMPLE: ...\nQUIZ_Q: True/False statement\n"
                "TOPIC: Topic 2\nCONCEPT: Concept 2\nEXPLANATION: ...\nEXAMPLE: ...\nQUIZ_Q: True/False statement"
            )
            completion = gateway.chat_completion(
                [
                    {"role": "system", "content": f"Follow the exact line prefixes.\n{lang_rule}"},
                    {"role": "user", "content": tag_prompt},
                ],
                role_tier="primary",
                temperature=0.2,
                max_tokens=1200,
            )
            parsed = _parse_tag_journey_fallback(completion["content"], sess["chapter"])

        enriched = _enrich_journey_visuals(parsed, sess["subject"], sess["chapter"])
        max_v = conn.execute(
            "SELECT COALESCE(MAX(journey_version), 0) FROM chapter_journeys "
            "WHERE canonical_chapter_id = ? AND curriculum_version = ? AND language = ?",
            (chap_id, curr_ver, lang),
        ).fetchone()[0]
        next_v = int(max_v) + 1

        cur = conn.execute(
            "INSERT INTO chapter_journeys "
            "(canonical_chapter_id, curriculum_version, journey_version, language, status, is_active, "
            "intro_json, topics_json, revision_json, assessment_json, model_used) "
            "VALUES (?, ?, ?, ?, 'ready', 1, ?, ?, ?, ?, ?)",
            (
                chap_id,
                curr_ver,
                next_v,
                lang,
                json.dumps(enriched.get("intro") or {}, ensure_ascii=False),
                json.dumps(enriched.get("topics") or [], ensure_ascii=False),
                json.dumps(enriched.get("revision") or {}, ensure_ascii=False),
                json.dumps(enriched.get("assessment") or [], ensure_ascii=False),
                completion["model_used"],
            ),
        )
        journey_id = int(cur.lastrowid)
        conn.commit()
        prog = _get_or_init_progress(conn, student_id, chap_id, journey_id)
        return {
            "journey": {
                "id": journey_id,
                "canonical_chapter_id": chap_id,
                "curriculum_version": curr_ver,
                "journey_version": next_v,
                "language": lang,
                "model_used": completion["model_used"],
                "intro": enriched.get("intro") or {},
                "topics": enriched.get("topics") or [],
                "revision": enriched.get("revision") or {},
                "assessment": enriched.get("assessment") or [],
            },
            "progress": prog,
        }
    finally:
        with _JOURNEY_LOCK:
            done_ev = _JOURNEY_EVENTS.pop(sf_key, None)
            if done_ev is not None:
                done_ev.set()


def update_journey_stage(
    conn: sqlite3.Connection,
    *,
    student_id: int,
    canonical_chapter_id: int,
    stage: str,
    topic_index: int = 0,
    completed_topic_index: Optional[int] = None,
) -> dict:
    valid_stages = {"intro", "topic", "topic_quiz", "revision", "assessment", "completed"}
    if stage not in valid_stages:
        raise ValueError(f"Invalid stage: {stage}")
    row = conn.execute(
        "SELECT * FROM student_chapter_progress WHERE student_id = ? AND canonical_chapter_id = ?",
        (student_id, canonical_chapter_id),
    ).fetchone()
    if not row:
        raise ValueError("Chapter progress not initialized")
    completed = json.loads(row["completed_topics_json"] or "[]")
    if completed_topic_index is not None and completed_topic_index not in completed:
        completed.append(int(completed_topic_index))
    conn.execute(
        "UPDATE student_chapter_progress SET current_stage = ?, current_topic_index = ?, "
        "completed_topics_json = ?, updated_at = datetime('now') WHERE id = ?",
        (stage, max(0, int(topic_index)), json.dumps(completed), row["id"]),
    )
    conn.commit()
    return _get_or_init_progress(conn, student_id, canonical_chapter_id, int(row["journey_id"] or 0))


def evaluate_journey_quiz(
    conn: sqlite3.Connection,
    gateway: LLMGateway,
    *,
    student_id: int,
    session_id: int,
    canonical_chapter_id: int,
    topic_index: int,
    question: dict,
    student_answer: str,
    difficulty: str = "medium",
    is_final_assessment: bool = False,
) -> dict:
    qtype = str(question.get("question_type") or "mcq").lower()
    prompt_txt = str(question.get("prompt") or "")
    explanation = str(question.get("explanation") or "")
    ans_clean = (student_answer or "").strip()
    q_hash = hashlib.sha256(f"{qtype}|{prompt_txt}".encode("utf-8")).hexdigest()[:24]

    if qtype in ("mcq", "true_false") and question.get("correct_answer") is not None:
        expected = str(question["correct_answer"]).strip().lower()
        given = ans_clean.lower()
        is_correct = given == expected or given.startswith(expected + " ")
        if is_correct:
            feedback = f"Well done! {explanation or 'You got the concept right.'}"
        else:
            feedback = (
                f"Not quite — the correct answer is '{question['correct_answer']}'. "
                f"{explanation or 'Let us review this idea with a simpler example.'}"
            )
    elif qtype == "match" and isinstance(question.get("pairs"), dict):
        expected_pairs = {str(k).strip().lower(): str(v).strip().lower() for k, v in question["pairs"].items()}
        try:
            given_pairs = json.loads(ans_clean) if ans_clean.startswith("{") else {}
        except Exception:
            given_pairs = {}
        given_pairs_norm = (
            {str(k).strip().lower(): str(v).strip().lower() for k, v in given_pairs.items()}
            if isinstance(given_pairs, dict)
            else {}
        )
        is_correct = bool(expected_pairs) and all(
            given_pairs_norm.get(k, "") == v for k, v in expected_pairs.items()
        )
        feedback = (
            f"Great matching! {explanation}" if is_correct
            else f"Some matches need another look. {explanation}"
        )
    else:
        # Short answer / application evaluation via LLM with deterministic keyword fallback
        expected_pts = str(question.get("expected_points") or explanation or prompt_txt)
        try:
            eval_prompt = (
                f"Question: {prompt_txt}\nExpected key points: {expected_pts}\nStudent answer: {ans_clean}\n"
                'Evaluate kindly. Return ONLY JSON: {"is_correct": true/false, "feedback": "1-2 encouraging sentences"}'
            )
            comp = gateway.chat_completion(
                [{"role": "system", "content": "Strict JSON only."}, {"role": "user", "content": eval_prompt}],
                role_tier="lightweight",
                temperature=0.1,
                max_tokens=220,
            )
            ev = _extract_json_block(comp["content"])
            is_correct = bool(ev.get("is_correct"))
            feedback = str(ev.get("feedback") or explanation or "Good effort!")
        except Exception:
            tokens = [w.lower() for w in expected_pts.split() if len(w) > 3]
            is_correct = any(t in ans_clean.lower() for t in tokens[:4]) if tokens else len(ans_clean) >= 4
            feedback = f"Nice effort! {explanation}" if is_correct else f"Close! Key idea: {expected_pts}"

    conn.execute(
        "INSERT INTO quiz_attempts "
        "(student_id, session_id, canonical_chapter_id, topic_index, question_type, question_hash, "
        "student_answer, is_correct, difficulty, feedback) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (student_id, session_id, canonical_chapter_id, topic_index, qtype, q_hash, ans_clean, 1 if is_correct else 0, difficulty, feedback),
    )

    # Compute per-topic accuracy and weak topics from actual attempts
    rows = conn.execute(
        "SELECT topic_index, is_correct FROM quiz_attempts "
        "WHERE student_id = ? AND canonical_chapter_id = ?",
        (student_id, canonical_chapter_id),
    ).fetchall()
    stats: dict[str, dict] = {}
    for r in rows:
        tk = str(r["topic_index"])
        if tk not in stats:
            stats[tk] = {"correct": 0, "total": 0}
        stats[tk]["total"] += 1
        stats[tk]["correct"] += int(r["is_correct"])

    weak = [int(tk) for tk, st in stats.items() if st["total"] > 0 and (st["correct"] / st["total"]) < 0.6]
    next_difficulty = "hard" if is_correct and difficulty == "medium" else ("easy" if not is_correct else difficulty)

    # Expressive teacher mascot mood
    prev_wrong = sum(1 for r in rows if int(r["topic_index"]) == int(topic_index) and int(r["is_correct"]) == 0)
    if is_correct:
        mascot_mood = "celebrating"
    elif prev_wrong >= 2:
        mascot_mood = "explaining"
    else:
        mascot_mood = "encouraging"

    prog_row = conn.execute(
        "SELECT * FROM student_chapter_progress WHERE student_id = ? AND canonical_chapter_id = ?",
        (student_id, canonical_chapter_id),
    ).fetchone()
    if prog_row:
        total_c = sum(v["correct"] for v in stats.values())
        total_n = max(1, sum(v["total"] for v in stats.values()))
        score_pct = int(round((total_c / total_n) * 100))
        if is_final_assessment:
            conn.execute(
                "UPDATE student_chapter_progress SET topic_scores_json = ?, weak_topics_json = ?, "
                "assessment_score = ?, assessment_completed = 1, current_stage = 'completed', "
                "updated_at = datetime('now') WHERE id = ?",
                (json.dumps(stats), json.dumps(weak), score_pct, prog_row["id"]),
            )
            record_qualifying_streak_activity(conn, "completed_lesson", reference_id=session_id, student_id=student_id)
        else:
            conn.execute(
                "UPDATE student_chapter_progress SET topic_scores_json = ?, weak_topics_json = ?, "
                "updated_at = datetime('now') WHERE id = ?",
                (json.dumps(stats), json.dumps(weak), prog_row["id"]),
            )
    conn.commit()
    return {
        "is_correct": is_correct,
        "feedback": feedback,
        "mascot_mood": mascot_mood,
        "next_difficulty": next_difficulty,
        "suggest_reexplain": not is_correct,
        "topic_scores": stats,
        "weak_topics": weak,
    }
