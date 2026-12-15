"""Phase 5: Documented Python integration APIs for Mimo's teaching engine."""

import hashlib
import sqlite3
from collections import defaultdict
from typing import Optional

from mimo_curriculum.processors import VALID_STATUSES
from mimo_curriculum.retrieval import get_chapter_overview, retrieve_knowledge


def get_grade_subjects_and_books(conn: sqlite3.Connection, grade: str) -> list[dict]:
    """Return all subjects and their books for a given grade/level."""
    rows = conn.execute(
        "SELECT s.name AS subject, b.name AS book, "
        "COUNT(DISTINCT c.id) AS canonical_chapter_count "
        "FROM grades g "
        "JOIN subjects s ON s.grade_id = g.id "
        "JOIN books b ON b.subject_id = s.id "
        "LEFT JOIN canonical_chapters c ON c.book_id = b.id "
        "WHERE g.name = ? "
        "GROUP BY s.id, b.id "
        "ORDER BY s.name ASC, b.name ASC",
        (grade,),
    ).fetchall()

    subjects: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        subjects[r["subject"]].append(
            {
                "book": r["book"],
                "canonical_chapter_count": r["canonical_chapter_count"],
            }
        )
    return [{"subject": subj, "books": books} for subj, books in subjects.items()]


def list_chapters(
    conn: sqlite3.Connection,
    grade: str,
    subject: str,
    book: Optional[str] = None,
) -> list[dict]:
    """List canonical chapters for a grade and subject (optionally filtered by book)."""
    sql = (
        "SELECT c.id AS canonical_chapter_id, b.name AS book, "
        "c.chapter_name, c.chapter_number, c.source_row_count, "
        "COUNT(CASE WHEN r.student_visible = 1 THEN 1 END) AS resource_count "
        "FROM grades g "
        "JOIN subjects s ON s.grade_id = g.id "
        "JOIN books b ON b.subject_id = s.id "
        "JOIN canonical_chapters c ON c.book_id = b.id "
        "LEFT JOIN resources r ON r.canonical_chapter_id = c.id "
        "WHERE g.name = ? AND s.name = ?"
    )
    params: list = [grade, subject]
    if book:
        sql += " AND b.name = ?"
        params.append(book)
    sql += " GROUP BY c.id ORDER BY b.name ASC, c.id ASC"
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def get_chapter_resources(
    conn: sqlite3.Connection,
    grade: str,
    subject: str,
    book: str,
    chapter: str,
    chapter_number: Optional[str] = None,
    include_hidden: bool = False,
) -> list[dict]:
    """Return student-visible resource metadata records and processing statuses for a chapter."""
    overview = get_chapter_overview(
        conn,
        grade,
        subject,
        book,
        chapter,
        chapter_number=chapter_number,
        include_hidden=include_hidden,
    )
    if not overview:
        return []
    return overview["resources"]


def retrieve_knowledge_for_question(
    conn: sqlite3.Connection,
    question: str,
    *,
    grade: Optional[str] = None,
    subject: Optional[str] = None,
    book: Optional[str] = None,
    chapter: Optional[str] = None,
    topic: Optional[str] = None,
    limit: int = 10,
) -> list[dict]:
    """Find relevant knowledge items with source references for a student question."""
    return retrieve_knowledge(
        conn,
        grade=grade,
        subject=subject,
        book=book,
        chapter=chapter,
        topic=topic,
        question=question,
        limit=limit,
    )


def get_chapter_teaching_outline(
    conn: sqlite3.Connection,
    grade: str,
    subject: str,
    book: str,
    chapter: str,
    chapter_number: Optional[str] = None,
) -> Optional[dict]:
    """Build a structured teaching outline separating source-derived and AI knowledge."""
    overview = get_chapter_overview(
        conn, grade, subject, book, chapter, chapter_number=chapter_number
    )
    if not overview:
        return None

    source_derived: dict[str, list[dict]] = defaultdict(list)
    ai_supplementary: dict[str, list[dict]] = defaultdict(list)

    for item in overview["knowledge"]:
        target = (
            ai_supplementary
            if item["source_origin"] == "ai_supplementary"
            else source_derived
        )
        target[item["knowledge_type"]].append(
            {
                "title": item["title"],
                "content": item["content"],
                "page_or_timestamp_ref": item["page_or_timestamp_ref"],
                "source_reference": item["source_reference"],
            }
        )

    status_counts: dict[str, int] = defaultdict(int)
    for res in overview["resources"]:
        status_counts[res["processing_status"]] += 1

    return {
        "chapter": overview["chapter"],
        "resource_status_summary": dict(status_counts),
        "source_derived_outline": dict(source_derived),
        "ai_supplementary_outline": dict(ai_supplementary),
        "curriculum_content_ready": len(overview["knowledge"]) > 0,
    }


def record_resource_processing_status(
    conn: sqlite3.Connection,
    resource_id: int,
    status: str,
    *,
    extracted_text: Optional[str] = None,
    content_hash: Optional[str] = None,
    error_detail: Optional[str] = None,
) -> None:
    """Safely record a resource's processing status; never allows Processed without text."""
    if status not in VALID_STATUSES:
        raise ValueError(f"Invalid processing status: {status!r}")
    if status == "Processed" and not (extracted_text and extracted_text.strip()):
        raise ValueError("Cannot mark resource 'Processed' without non-empty extracted_text.")

    if status == "Processed" and not content_hash and extracted_text:
        content_hash = hashlib.sha256(extracted_text.encode("utf-8")).hexdigest()

    conn.execute(
        "UPDATE resources SET processing_status = ?, extracted_text = COALESCE(?, extracted_text), "
        "content_hash = COALESCE(?, content_hash), error_detail = ?, updated_at = datetime('now') "
        "WHERE id = ?",
        (status, extracted_text, content_hash, error_detail, resource_id),
    )
    conn.commit()
