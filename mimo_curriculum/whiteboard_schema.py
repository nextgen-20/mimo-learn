"""Strict schema validation for AI-generated whiteboard instructions and 3D scenes."""

from typing import Any, Optional

ALLOWED_ELEMENT_TYPES = {
    "heading",
    "text",
    "equation",
    "step",
    "arrow",
    "underline",
    "highlight",
    "annotation",
    "table",
    "chart",
    "flowchart",
    "diagram",
}

ALLOWED_3D_PRIMITIVES = {
    "sphere",
    "box",
    "cylinder",
    "cone",
    "torus",
    "ring",
    "bond",
    "arrow",
}

ALLOWED_SCENE_TYPES = {
    "geometry",
    "molecule",
    "atom",
    "cell_biology",
    "plant_cell",
    "heart",
    "digestive_system",
    "solar_system",
    "physics_vector",
    "earth_layers",
}


def _safe_str(val: Any, max_len: int = 400) -> str:
    if val is None:
        return ""
    s = str(val).strip()
    # Strip any HTML angle brackets to prevent arbitrary HTML injection
    s = s.replace("<", "(").replace(">", ")")
    return s[:max_len]


def _safe_vec3(val: Any, default: list[float]) -> list[float]:
    if isinstance(val, (list, tuple)) and len(val) == 3:
        try:
            return [round(float(val[0]), 3), round(float(val[1]), 3), round(float(val[2]), 3)]
        except (TypeError, ValueError):
            pass
    return list(default)


def _safe_color(val: Any, default: str = "#7956E8") -> str:
    s = str(val or "").strip()
    if s.startswith("#") and len(s) in (4, 7) and all(c in "0123456789abcdefABCDEF" for c in s[1:]):
        return s
    return default


def validate_whiteboard_element(raw: Any) -> Optional[dict]:
    if not isinstance(raw, dict):
        return None
    etype = str(raw.get("type") or "").strip().lower()
    if etype not in ALLOWED_ELEMENT_TYPES:
        return None

    clean: dict[str, Any] = {"type": etype}
    if etype in ("heading", "text", "step", "annotation"):
        txt = _safe_str(raw.get("text") or raw.get("content"))
        if not txt:
            return None
        clean["text"] = txt
        if raw.get("narration"):
            clean["narration"] = _safe_str(raw.get("narration"), 500)
    elif etype == "equation":
        eq = _safe_str(raw.get("latex") or raw.get("text"))
        if not eq:
            return None
        clean["latex"] = eq
        if raw.get("label"):
            clean["label"] = _safe_str(raw.get("label"), 120)
    elif etype in ("highlight", "underline"):
        target = _safe_str(raw.get("target") or raw.get("text"), 160)
        if not target:
            return None
        clean["target"] = target
    elif etype == "arrow":
        clean["from"] = _safe_str(raw.get("from"), 100)
        clean["to"] = _safe_str(raw.get("to"), 100)
        if raw.get("label"):
            clean["label"] = _safe_str(raw.get("label"), 100)
    elif etype == "table":
        headers = [_safe_str(h, 80) for h in (raw.get("headers") or [])[:6]]
        rows = [[_safe_str(c, 120) for c in row[:6]] for row in (raw.get("rows") or [])[:8] if isinstance(row, list)]
        if not headers and not rows:
            return None
        clean["headers"] = headers
        clean["rows"] = rows
    elif etype == "chart":
        items = []
        for it in (raw.get("data") or [])[:8]:
            if isinstance(it, dict) and it.get("label") is not None:
                try:
                    items.append({"label": _safe_str(it["label"], 60), "value": float(it.get("value", 0))})
                except (TypeError, ValueError):
                    continue
        if not items:
            return None
        clean["data"] = items
        clean["unit"] = _safe_str(raw.get("unit"), 24)
    elif etype in ("flowchart", "diagram"):
        nodes = [_safe_str(n, 100) for n in (raw.get("nodes") or [])[:8] if _safe_str(n, 100)]
        if not nodes:
            return None
        clean["nodes"] = nodes
        if raw.get("title"):
            clean["title"] = _safe_str(raw.get("title"), 120)

    return clean


def validate_scene_3d(raw: Any) -> Optional[dict]:
    if not isinstance(raw, dict):
        return None
    stype = str(raw.get("scene_type") or "").strip().lower()
    if stype not in ALLOWED_SCENE_TYPES:
        return None

    objects = []
    for obj in (raw.get("objects") or [])[:32]:
        if not isinstance(obj, dict):
            continue
        prim = str(obj.get("primitive") or "").strip().lower()
        if prim not in ALLOWED_3D_PRIMITIVES:
            continue
        clean_obj: dict[str, Any] = {
            "id": _safe_str(obj.get("id") or f"obj_{len(objects)}", 48),
            "primitive": prim,
            "label": _safe_str(obj.get("label"), 64),
            "position": _safe_vec3(obj.get("position"), [0.0, 0.0, 0.0]),
            "rotation": _safe_vec3(obj.get("rotation"), [0.0, 0.0, 0.0]),
            "scale": _safe_vec3(obj.get("scale"), [1.0, 1.0, 1.0]),
            "color": _safe_color(obj.get("color"), "#7956E8"),
            "highlighted": bool(obj.get("highlighted", False)),
            "opacity": max(0.15, min(1.0, float(obj.get("opacity", 1.0)) if isinstance(obj.get("opacity", 1.0), (int, float)) else 1.0)),
        }
        if prim == "bond":
            clean_obj["start"] = _safe_vec3(obj.get("start"), [0.0, 0.0, 0.0])
            clean_obj["end"] = _safe_vec3(obj.get("end"), [1.0, 0.0, 0.0])
        objects.append(clean_obj)

    if not objects:
        return None

    dur = raw.get("segment_duration_sec", 14)
    try:
        seg_dur = max(6, min(60, int(dur)))
    except (TypeError, ValueError):
        seg_dur = 14

    anim = str(raw.get("animate") or "none").strip().lower()
    if anim not in ("none", "orbit", "pulse", "flow"):
        anim = "none"

    seq = []
    for step in (raw.get("highlight_sequence") or [])[:12]:
        if isinstance(step, dict) and step.get("object_id"):
            seq.append({
                "object_id": _safe_str(step["object_id"], 48),
                "label": _safe_str(step.get("label"), 64),
                "caption": _safe_str(step.get("caption"), 180),
            })

    return {
        "scene_type": stype,
        "title": _safe_str(raw.get("title"), 120) or "3D Visual Model",
        "caption": _safe_str(raw.get("caption"), 240),
        "camera_position": _safe_vec3(raw.get("camera_position"), [0.0, 2.2, 5.2]),
        "segment_duration_sec": seg_dur,
        "animate": anim,
        "highlight_sequence": seq,
        "objects": objects,
    }


def validate_whiteboard_payload(raw: dict) -> dict:
    """Validate complete whiteboard + optional 3D scene payload."""
    if not isinstance(raw, dict):
        raise ValueError("Whiteboard payload must be a JSON object.")

    elements = []
    for el in raw.get("elements") or []:
        valid = validate_whiteboard_element(el)
        if valid:
            elements.append(valid)

    if not elements:
        raise ValueError("Whiteboard payload produced zero valid drawable elements.")

    scene_3d = validate_scene_3d(raw.get("scene_3d"))
    return {
        "slide_title": _safe_str(raw.get("slide_title") or "Interactive Whiteboard", 140),
        "narration": _safe_str(raw.get("narration"), 1200),
        "elements": elements,
        "scene_3d": scene_3d,
        "understanding_question": _safe_str(raw.get("understanding_question"), 300),
    }
