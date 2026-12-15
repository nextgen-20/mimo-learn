"""Phase 4: Mimo curriculum retrieval service with FTS5 and full source attribution."""

import re
import sqlite3
from typing import Optional

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "define", "do",
    "does", "explain", "for", "from", "give", "how", "in", "is", "it", "me",
    "of", "on", "or", "tell", "that", "the", "this", "to", "what", "when",
    "where", "which", "who", "why", "with",
}


def _fts_query(text: str) -> str:
    tokens = re.findall(r"[A-Za-z0-9_]+", text)
    if not tokens:
        return ""
    keywords = [t for t in tokens if t.lower() not in STOPWORDS]
    chosen = keywords if keywords else tokens
    return " OR ".join(f'"{t}"' for t in chosen[:12])


def retrieve_knowledge(
    conn: sqlite3.Connection,
    *,
    grade: Optional[str] = None,
    subject: Optional[str] = None,
    book: Optional[str] = None,
    chapter: Optional[str] = None,
    topic: Optional[str] = None,
    question: Optional[str] = None,
    source_origin: Optional[str] = None,
    limit: int = 20,
) -> list[dict]:
    """Retrieve structured knowledge and source references for Mimo's teaching engine."""
    where_clauses = []
    params: list = []

    if grade:
        where_clauses.append("g.name = ?")
        params.append(grade)
    if subject:
        where_clauses.append("s.name = ?")
        params.append(subject)
    if book:
        where_clauses.append("b.name = ?")
        params.append(book)
    if chapter:
        where_clauses.append("c.chapter_name = ?")
        params.append(chapter)
    if topic:
        where_clauses.append("(ek.topic LIKE ? OR ek.title LIKE ?)")
        params.extend([f"%{topic}%", f"%{topic}%"])
    if source_origin:
        where_clauses.append("ek.source_origin = ?")
        params.append(source_origin)

    fts_expr = _fts_query(question) if question else ""

    if fts_expr:
        base_sql = (
            "SELECT ek.id, ek.knowledge_type, ek.topic, ek.title, ek.content, "
            "ek.source_excerpt, ek.source_origin, ek.page_or_timestamp_ref, "
            "ek.source_reference, ek.confidence, "
            "g.name AS grade, s.name AS subject, b.name AS book, "
            "c.chapter_name AS chapter, c.chapter_number AS chapter_number, "
            "r.resource_type, r.raw_value AS resource_url, "
            "bm25(knowledge_fts) AS rank "
            "FROM knowledge_fts "
            "JOIN extracted_knowledge ek ON ek.id = knowledge_fts.rowid "
            "JOIN canonical_chapters c ON c.id = ek.canonical_chapter_id "
            "JOIN books b ON b.id = c.book_id "
            "JOIN subjects s ON s.id = b.subject_id "
            "JOIN grades g ON g.id = s.grade_id "
            "LEFT JOIN resources r ON r.id = ek.resource_id "
            "WHERE knowledge_fts MATCH ? "
        )
        all_params = [fts_expr] + params
        if where_clauses:
            base_sql += " AND " + " AND ".join(where_clauses)
        base_sql += " ORDER BY rank ASC LIMIT ?"
        all_params.append(int(limit))
    else:
        base_sql = (
            "SELECT ek.id, ek.knowledge_type, ek.topic, ek.title, ek.content, "
            "ek.source_excerpt, ek.source_origin, ek.page_or_timestamp_ref, "
            "ek.source_reference, ek.confidence, "
            "g.name AS grade, s.name AS subject, b.name AS book, "
            "c.chapter_name AS chapter, c.chapter_number AS chapter_number, "
            "r.resource_type, r.raw_value AS resource_url "
            "FROM extracted_knowledge ek "
            "JOIN canonical_chapters c ON c.id = ek.canonical_chapter_id "
            "JOIN books b ON b.id = c.book_id "
            "JOIN subjects s ON s.id = b.subject_id "
            "JOIN grades g ON g.id = s.grade_id "
            "LEFT JOIN resources r ON r.id = ek.resource_id "
        )
        all_params = list(params)
        if where_clauses:
            base_sql += " WHERE " + " AND ".join(where_clauses)
        base_sql += " ORDER BY ek.id ASC LIMIT ?"
        all_params.append(int(limit))

    rows = conn.execute(base_sql, all_params).fetchall()
    return [dict(row) for row in rows]


def get_chapter_overview(
    conn: sqlite3.Connection,
    grade: str,
    subject: str,
    book: str,
    chapter: str,
    chapter_number: Optional[str] = None,
    include_hidden: bool = False,
) -> Optional[dict]:
    """Return canonical chapter metadata, resource statuses, and extracted knowledge."""
    sql = (
        "SELECT c.id, c.chapter_name, c.chapter_number, c.source_row_count, "
        "g.name AS grade, s.name AS subject, b.name AS book "
        "FROM canonical_chapters c "
        "JOIN books b ON b.id = c.book_id "
        "JOIN subjects s ON s.id = b.subject_id "
        "JOIN grades g ON g.id = s.grade_id "
        "WHERE g.name = ? AND s.name = ? AND b.name = ? AND c.chapter_name = ?"
    )
    params: list = [grade, subject, book, chapter]
    if chapter_number is not None:
        sql += " AND c.chapter_number = ?"
        params.append(str(chapter_number))
    sql += " LIMIT 1"

    chap = conn.execute(sql, params).fetchone()
    if not chap:
        return None

    vis_filter = "" if include_hidden else " AND student_visible = 1"
    resources = conn.execute(
        f"SELECT id, resource_type, label, raw_value, classification, platform, "
        f"url_reuse_status, processing_status, source_reference, student_visible, visibility_reason "
        f"FROM resources WHERE canonical_chapter_id = ?{vis_filter} ORDER BY id ASC",
        (chap["id"],),
    ).fetchall()

    knowledge = conn.execute(
        "SELECT id, knowledge_type, topic, title, content, source_excerpt, "
        "source_origin, page_or_timestamp_ref, source_reference "
        "FROM extracted_knowledge WHERE canonical_chapter_id = ? ORDER BY id ASC",
        (chap["id"],),
    ).fetchall()

    return {
        "chapter": dict(chap),
        "resources": [dict(r) for r in resources],
        "knowledge": [dict(k) for k in knowledge],
    }
