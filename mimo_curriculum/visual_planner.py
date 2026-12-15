"""AI Visual Planner: versioned Master Slide Visuals + session-isolated personalized visuals."""

import hashlib
import json
import sqlite3
import threading
from typing import Optional

from mimo_curriculum.language import build_language_system_instruction, detect_language_request
from mimo_curriculum.llm_gateway import LLMGateway, ProviderUnavailableError
from mimo_curriculum.scene_generator import build_subject_scene_3d
from mimo_curriculum.teaching_engine import _extract_json_block
from mimo_curriculum.whiteboard_schema import validate_whiteboard_payload

_VIS_LOCK = threading.Lock()
_VIS_EVENTS: dict[tuple, threading.Event] = {}


def _make_cache_key(
    chapter_id: Optional[int],
    subject: str,
    chapter: str,
    topic: str,
    language: str,
    custom_request: str = "",
    session_id: Optional[int] = None,
) -> str:
    # Personalized requests are strictly scoped to session_id so students never share personalized context
    scope = f"sess:{session_id}" if (custom_request.strip() and session_id is not None) else "shared"
    raw = f"{scope}|{chapter_id}|{subject}|{chapter}|{topic}|{language}|{custom_request.strip().lower()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def _parse_tag_visual_fallback(text: str, title: str, subject: str, chapter: str, topic: str) -> dict:
    """Parse tag-delimited whiteboard output if a smaller model fails strict JSON."""
    elements = []
    narration_parts = []
    question = ""

    for ln in text.splitlines():
        s = ln.strip()
        if not s or ":" not in s:
            continue
        k, v = s.split(":", 1)
        key = k.strip().upper()
        val = v.strip()
        if not val:
            continue
        if key == "HEADING":
            elements.append({"type": "heading", "text": val})
        elif key == "TEXT":
            elements.append({"type": "text", "text": val})
            narration_parts.append(val)
        elif key == "EQUATION":
            elements.append({"type": "equation", "latex": val})
        elif key == "STEP":
            elements.append({"type": "step", "text": val})
            narration_parts.append(val)
        elif key == "ANNOTATION":
            elements.append({"type": "annotation", "text": val})
        elif key == "HIGHLIGHT":
            elements.append({"type": "highlight", "target": val})
        elif key == "DIAGRAM":
            nodes = [n.strip() for n in val.replace("→", "->").split("->") if n.strip()]
            if nodes:
                elements.append({"type": "diagram", "nodes": nodes})
        elif key == "QUESTION":
            question = val

    if not elements:
        raise ProviderUnavailableError("invalid_visual_output", "Model returned no drawable whiteboard elements.", retryable=True)

    return validate_whiteboard_payload({
        "slide_title": title,
        "narration": " ".join(narration_parts),
        "elements": elements,
        "scene_3d": build_subject_scene_3d(subject, chapter, topic),
        "understanding_question": question,
    })


def _load_master_slide_visual(
    conn: sqlite3.Connection,
    master_slide_id: int,
    language: str,
) -> Optional[dict]:
    row = conn.execute(
        "SELECT whiteboard_json, scene_3d_json, understanding_question, visual_version, model_used "
        "FROM master_slide_visuals WHERE master_slide_id = ? AND language = ? "
        "AND is_active = 1 AND status = 'ready' ORDER BY visual_version DESC LIMIT 1",
        (master_slide_id, language),
    ).fetchone()
    if not row:
        return None
    payload = json.loads(row["whiteboard_json"] or "{}")
    payload["scene_3d"] = json.loads(row["scene_3d_json"]) if row["scene_3d_json"] else None
    if row["understanding_question"] and not payload.get("understanding_question"):
        payload["understanding_question"] = row["understanding_question"]
    return {
        "cached": True,
        "visual_version": row["visual_version"],
        "model_used": row["model_used"],
        "language": language,
        "is_personalized": False,
        "visual": payload,
    }


def generate_classroom_visuals(
    conn: sqlite3.Connection,
    gateway: LLMGateway,
    *,
    canonical_chapter_id: Optional[int],
    grade: str,
    subject: str,
    book: str,
    chapter: str,
    topic: str = "",
    objective: str = "",
    explanation: str = "",
    language: str = "English",
    custom_request: str = "",
    force_refresh: bool = False,
    master_slide_id: Optional[int] = None,
    session_id: Optional[int] = None,
) -> dict:
    """Generate or reuse versioned Master Slide Visuals, or session-scoped personalized visuals."""
    detected = detect_language_request(custom_request) if custom_request else None
    active_lang = detected or language or "English"
    topic_label = topic or chapter
    is_personalized = bool(custom_request.strip())

    # 1. Standard Master Slide Visual reuse (never regenerated per student unless explicitly refreshed)
    if master_slide_id is not None and not is_personalized and not force_refresh:
        existing = _load_master_slide_visual(conn, master_slide_id, active_lang)
        if existing:
            return existing

    # 2. Personalized or non-slide cache lookup (strictly session-scoped when personalized)
    cache_key = _make_cache_key(
        canonical_chapter_id, subject, chapter, topic_label, active_lang, custom_request, session_id=session_id
    )
    if not force_refresh and (master_slide_id is None or is_personalized):
        cached = conn.execute(
            "SELECT payload_json, model_used FROM classroom_visuals_cache WHERE cache_key = ?",
            (cache_key,),
        ).fetchone()
        if cached:
            payload = json.loads(cached["payload_json"])
            return {
                "cached": True,
                "model_used": cached["model_used"],
                "language": active_lang,
                "is_personalized": is_personalized,
                "visual": payload,
            }

    # 3. Singleflight coordination for shared Master Slide Visuals
    sf_key = ("slide_vis", master_slide_id, active_lang) if (master_slide_id is not None and not is_personalized) else None
    is_leader = True
    ev: Optional[threading.Event] = None
    if sf_key is not None:
        is_leader = False
        with _VIS_LOCK:
            ev = _VIS_EVENTS.get(sf_key)
            if ev is None:
                ev = threading.Event()
                _VIS_EVENTS[sf_key] = ev
                is_leader = True

    if sf_key is not None and not is_leader and ev is not None:
        ev.wait(timeout=45)
        existing = _load_master_slide_visual(conn, master_slide_id, active_lang)  # type: ignore[arg-type]
        if existing:
            return existing

    try:
        lang_rule = build_language_system_instruction(active_lang)
        prompt = (
            f"You are Mimo's Visual AI Teacher for {grade}.\n"
            f"Subject: {subject} | Book: {book} | Chapter: {chapter}\n"
            f"Topic: {topic_label}\n"
            f"Objective: {objective or f'Explain {topic_label} clearly'}\n"
            f"Context: {explanation or 'Teach step by step like writing on a live whiteboard.'}\n"
        )
        if is_personalized:
            prompt += f"Student request: {custom_request}\nCreate a fresh visual slide answering this request.\n"

        prompt += (
            'Return ONLY valid JSON with:\n'
            '- "slide_title": short title\n'
            '- "narration": 2-4 spoken sentences synchronized with the board\n'
            '- "elements": list of 4-7 drawable objects, each with "type" from '
            '["heading","text","equation","step","arrow","underline","highlight","annotation","table","chart","flowchart","diagram"]\n'
            '  (e.g. {"type":"heading","text":"..."}, {"type":"equation","latex":"2^3 = 2 \\times 2 \\times 2 = 8"}, '
            '{"type":"step","text":"..."}, {"type":"highlight","target":"..."}, {"type":"annotation","text":"..."})\n'
            '- "understanding_question": one short chapter-relevant question to ask after narration stops.\n'
            f'Write all student-facing text in {active_lang}.'
        )
        prompt_hash = hashlib.sha256(f"{active_lang}|{prompt}".encode("utf-8")).hexdigest()[:16]

        completion = gateway.chat_completion(
            [
                {"role": "system", "content": f"Output strict valid JSON only.\n{lang_rule}"},
                {"role": "user", "content": prompt},
            ],
            role_tier="primary",
            temperature=0.2,
            max_tokens=1500,
        )

        try:
            raw_json = _extract_json_block(completion["content"])
            if not raw_json.get("scene_3d"):
                raw_json["scene_3d"] = build_subject_scene_3d(subject, chapter, topic_label)
            payload = validate_whiteboard_payload(raw_json)
        except (ProviderUnavailableError, ValueError):
            tag_prompt = (
                f"Create a visual whiteboard lesson in {active_lang} for {grade} {subject} - {topic_label}.\n"
                f"{'Student asked: ' + custom_request if is_personalized else ''}\n"
                "Use ONLY these line prefixes:\n"
                "HEADING: ...\nTEXT: ...\nEQUATION: ...\nSTEP: ...\nDIAGRAM: Step 1 -> Step 2 -> Step 3\n"
                "ANNOTATION: ...\nHIGHLIGHT: ...\nQUESTION: ..."
            )
            completion = gateway.chat_completion(
                [
                    {"role": "system", "content": f"Follow the exact line prefixes.\n{lang_rule}"},
                    {"role": "user", "content": tag_prompt},
                ],
                role_tier="primary",
                temperature=0.2,
                max_tokens=900,
            )
            payload = _parse_tag_visual_fallback(
                completion["content"], topic_label, subject, chapter, topic_label
            )

        if not payload.get("understanding_question"):
            if active_lang.lower().startswith("hi"):
                payload["understanding_question"] = f"'{topic_label}' के मुख्य विचार को अपने शब्दों में समझाइए।"
            else:
                payload["understanding_question"] = f"In your own words, what is the key idea behind {topic_label}?"

        # Persist standard visual to versioned master_slide_visuals when master_slide_id is present
        if master_slide_id is not None and not is_personalized:
            max_v = conn.execute(
                "SELECT COALESCE(MAX(visual_version), 0) FROM master_slide_visuals "
                "WHERE master_slide_id = ? AND language = ?",
                (master_slide_id, active_lang),
            ).fetchone()[0]
            next_v = int(max_v) + 1
            conn.execute(
                "UPDATE master_slide_visuals SET is_active = 0, status = 'superseded' "
                "WHERE master_slide_id = ? AND language = ? AND is_active = 1",
                (master_slide_id, active_lang),
            )
            wb_only = {k: v for k, v in payload.items() if k != "scene_3d"}
            conn.execute(
                "INSERT INTO master_slide_visuals "
                "(master_slide_id, visual_version, language, status, is_active, whiteboard_json, "
                "scene_3d_json, diagram_spec, understanding_question, model_used, prompt_hash) "
                "VALUES (?, ?, ?, 'ready', 1, ?, ?, ?, ?, ?, ?)",
                (
                    master_slide_id,
                    next_v,
                    active_lang,
                    json.dumps(wb_only, ensure_ascii=False),
                    json.dumps(payload.get("scene_3d"), ensure_ascii=False) if payload.get("scene_3d") else None,
                    "",
                    payload.get("understanding_question") or "",
                    completion["model_used"],
                    prompt_hash,
                ),
            )
            conn.commit()
            return {
                "cached": False,
                "visual_version": next_v,
                "model_used": completion["model_used"],
                "language": active_lang,
                "is_personalized": False,
                "visual": payload,
            }

        # Persist to classroom_visuals_cache (session-scoped if personalized)
        conn.execute(
            "INSERT OR REPLACE INTO classroom_visuals_cache "
            "(cache_key, canonical_chapter_id, subject, topic, language, payload_json, model_used, session_id, is_personalized) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                cache_key,
                canonical_chapter_id,
                subject,
                topic_label,
                active_lang,
                json.dumps(payload, ensure_ascii=False),
                completion["model_used"],
                session_id if is_personalized else None,
                1 if is_personalized else 0,
            ),
        )
        conn.commit()
        return {
            "cached": False,
            "model_used": completion["model_used"],
            "language": active_lang,
            "is_personalized": is_personalized,
            "visual": payload,
        }
    finally:
        if sf_key is not None and is_leader:
            with _VIS_LOCK:
                done_ev = _VIS_EVENTS.pop(sf_key, None)
                if done_ev is not None:
                    done_ev.set()
