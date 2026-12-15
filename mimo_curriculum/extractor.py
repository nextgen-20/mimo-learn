"""Phase 3: Convert processed resource text into structured educational knowledge."""

import re
import sqlite3
from typing import Optional

PREFIX_MAP = {
    "concept": "concept",
    "subtopic": "subtopic",
    "definition": "definition",
    "explanation": "explanation",
    "example": "example",
    "formula": "formula",
    "prerequisite": "prerequisite",
    "misconception": "misconception",
    "common misconception": "misconception",
    "practice question": "practice_question",
    "question": "practice_question",
}

REF_PATTERN = re.compile(r"\[(?:Page\s*\d+|p\.\s*\d+|\d{1,2}:\d{2}(?::\d{2})?)\]", re.IGNORECASE)


def parse_extracted_text(
    text: str,
    default_topic: str,
    source_reference: str,
) -> list[dict]:
    """Parse source text into typed knowledge items without inventing content."""
    items: list[dict] = []
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]

    for ln in lines:
        ref_match = REF_PATTERN.search(ln)
        page_or_ts = ref_match.group(0).strip("[]") if ref_match else None
        clean_ln = REF_PATTERN.sub("", ln).strip()
        if not clean_ln:
            continue

        ktype = "explanation"
        title = default_topic
        body = clean_ln

        if ":" in clean_ln:
            prefix, rest = clean_ln.split(":", 1)
            norm_prefix = prefix.strip().lower()
            if norm_prefix in PREFIX_MAP and rest.strip():
                ktype = PREFIX_MAP[norm_prefix]
                title = f"{default_topic} ({prefix.strip()})"
                body = rest.strip()

        items.append(
            {
                "knowledge_type": ktype,
                "topic": default_topic,
                "title": title,
                "content": body,
                "source_excerpt": ln,
                "source_origin": "source_derived",
                "page_or_timestamp_ref": page_or_ts,
                "source_reference": source_reference,
                "confidence": 1.0,
            }
        )

    return items


def extract_knowledge_for_processed_resources(
    conn: sqlite3.Connection,
    resource_id: Optional[int] = None,
) -> int:
    """Extract knowledge only from resources with processing_status == 'Processed'."""
    sql = (
        "SELECT r.id, r.canonical_chapter_id, r.extracted_text, r.source_reference, "
        "c.chapter_name "
        "FROM resources r "
        "JOIN canonical_chapters c ON c.id = r.canonical_chapter_id "
        "WHERE r.processing_status = 'Processed' "
        "AND r.extracted_text IS NOT NULL AND trim(r.extracted_text) != ''"
    )
    params: tuple = ()
    if resource_id is not None:
        sql += " AND r.id = ?"
        params = (resource_id,)

    rows = conn.execute(sql, params).fetchall()
    inserted = 0

    for row in rows:
        existing = conn.execute(
            "SELECT 1 FROM extracted_knowledge WHERE resource_id = ? LIMIT 1",
            (row["id"],),
        ).fetchone()
        if existing:
            continue

        items = parse_extracted_text(
            text=row["extracted_text"],
            default_topic=row["chapter_name"],
            source_reference=row["source_reference"],
        )
        for item in items:
            conn.execute(
                "INSERT INTO extracted_knowledge "
                "(resource_id, canonical_chapter_id, knowledge_type, topic, title, "
                "content, source_excerpt, source_origin, page_or_timestamp_ref, "
                "source_reference, confidence) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    row["id"],
                    row["canonical_chapter_id"],
                    item["knowledge_type"],
                    item["topic"],
                    item["title"],
                    item["content"],
                    item["source_excerpt"],
                    item["source_origin"],
                    item["page_or_timestamp_ref"],
                    item["source_reference"],
                    item["confidence"],
                ),
            )
            inserted += 1

    conn.commit()
    return inserted
