"""Safe, reversible curriculum resource visibility cleanup and audit report."""

import os
import sqlite3
from collections import Counter, defaultdict

WORKSPACE = os.environ.get("MIMO_WORKSPACE") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Explicit allowlist of student-facing resource types (excludes qr-code and unknown types)
STUDENT_ALLOWED_RESOURCE_TYPES = {
    "video",
    "vimeo",
    "flipbook",
    "worksheet",
    "lesson-plan",
    "detailed-solution",
    "workbook",
    "hpc",
    "question-paper",
    "test-paper-solution",
    "audio",
}

FLIPBOOK_EXCEPTION_TYPE = "flipbook"


def classify_visibility(resource_type: str, classification: str, processing_status: str) -> tuple[int, str]:
    """Return (student_visible, visibility_reason) without deleting source rows."""
    if resource_type == FLIPBOOK_EXCEPTION_TYPE:
        if classification == "valid_http_url":
            return 1, "flipbook_preserved"
        return 0, f"missing_or_empty_{classification}"

    if resource_type not in STUDENT_ALLOWED_RESOURCE_TYPES:
        return 0, "unsupported_resource_type"

    if classification == "valid_http_url":
        # Never exclude valid resources merely because they are Pending or Permission required
        return 1, "eligible_valid_url"

    if classification == "invalid_value":
        return 0, "broken_or_invalid_link"

    if classification in ("placeholder", "in_progress"):
        return 0, f"excluded_{classification}"

    return 0, f"missing_or_unusable_{classification}"


def apply_resource_cleanup(conn: sqlite3.Connection) -> dict:
    """Apply reversible student_visible flags and deduplicate identical per-chapter cards."""
    rows = conn.execute(
        "SELECT id, canonical_chapter_id, resource_type, raw_value, classification, processing_status "
        "FROM resources ORDER BY id ASC"
    ).fetchall()

    seen_chapter_cards: set[tuple[int, str, str]] = set()
    reason_counts = Counter()
    retained = 0
    excluded = 0

    updates = []
    for r in rows:
        vis, reason = classify_visibility(
            r["resource_type"], r["classification"], r["processing_status"]
        )
        if vis == 1:
            url = (r["raw_value"] or "").strip()
            card_key = (r["canonical_chapter_id"], r["resource_type"], url)
            if card_key in seen_chapter_cards:
                vis = 0
                reason = "duplicate_within_chapter"
            else:
                seen_chapter_cards.add(card_key)

        if vis == 1:
            retained += 1
        else:
            excluded += 1
        reason_counts[reason] += 1
        updates.append((vis, reason, r["id"]))

    conn.executemany(
        "UPDATE resources SET student_visible = ?, visibility_reason = ? WHERE id = ?",
        updates,
    )

    # Current Affairs cleanup
    ca_rows = conn.execute(
        "SELECT id, classification, processing_status FROM current_affairs ORDER BY id ASC"
    ).fetchall()
    ca_retained = 0
    ca_excluded = 0
    ca_updates = []
    for ca in ca_rows:
        if ca["classification"] == "valid_http_url":
            vis, reason = 1, "eligible_valid_url"
            ca_retained += 1
        else:
            vis, reason = 0, f"excluded_{ca['classification']}"
            ca_excluded += 1
        ca_updates.append((vis, reason, ca["id"]))

    conn.executemany(
        "UPDATE current_affairs SET student_visible = ?, visibility_reason = ? WHERE id = ?",
        ca_updates,
    )
    conn.commit()

    return {
        "total_resources_examined": len(rows),
        "resources_retained": retained,
        "resources_excluded": excluded,
        "current_affairs_examined": len(ca_rows),
        "current_affairs_retained": ca_retained,
        "current_affairs_excluded": ca_excluded,
        "reason_counts": dict(reason_counts),
    }


def generate_cleanup_report(conn: sqlite3.Connection, stats: dict, out_path: str | None = None) -> str:
    """Write a detailed markdown cleanup audit report with grade & type breakdowns."""
    out_path = out_path or os.path.join(WORKSPACE, "resource_cleanup_report.md")

    by_type = conn.execute(
        "SELECT resource_type, "
        "COUNT(*) AS total, "
        "SUM(CASE WHEN student_visible = 1 THEN 1 ELSE 0 END) AS retained, "
        "SUM(CASE WHEN student_visible = 0 THEN 1 ELSE 0 END) AS excluded "
        "FROM resources GROUP BY resource_type ORDER BY resource_type ASC"
    ).fetchall()

    by_grade = conn.execute(
        "SELECT g.name AS grade, "
        "COUNT(r.id) AS total, "
        "SUM(CASE WHEN r.student_visible = 1 THEN 1 ELSE 0 END) AS retained, "
        "SUM(CASE WHEN r.student_visible = 0 THEN 1 ELSE 0 END) AS excluded "
        "FROM grades g "
        "JOIN subjects s ON s.grade_id = g.id "
        "JOIN books b ON b.subject_id = s.id "
        "JOIN canonical_chapters c ON c.book_id = b.id "
        "JOIN resources r ON r.canonical_chapter_id = c.id "
        "GROUP BY g.id ORDER BY g.sort_order ASC"
    ).fetchall()

    rc = stats["reason_counts"]
    lines = [
        "# Mimo Curriculum Resource Cleanup Report",
        "",
        "## Summary",
        f"- **Total Repository Resources Examined**: {stats['total_resources_examined']}",
        f"- **Resources Retained (`student_visible = 1`)**: {stats['resources_retained']}",
        f"- **Resources Excluded (`student_visible = 0`, source preserved)**: {stats['resources_excluded']}",
        f"- **Flipbooks Preserved**: {rc.get('flipbook_preserved', 0)}",
        f"- **Unsupported Resource Type Excluded (`qr-code`)**: {rc.get('unsupported_resource_type', 0)}",
        f"- **Duplicate Within-Chapter Cards Hidden**: {rc.get('duplicate_within_chapter', 0)}",
        f"- **Broken / Invalid / Placeholder / Missing Excluded**: "
        f"{stats['resources_excluded'] - rc.get('unsupported_resource_type', 0) - rc.get('duplicate_within_chapter', 0)}",
        f"- **Current Affairs**: {stats['current_affairs_retained']} retained / {stats['current_affairs_excluded']} excluded (out of {stats['current_affairs_examined']})",
        "",
        "## Exclusion Breakdown by Reason",
        "",
        "| Visibility Reason | Count |",
        "|---|---:|",
    ]
    for reason, cnt in sorted(rc.items(), key=lambda x: (-x[1], x[0])):
        lines.append(f"| `{reason}` | {cnt} |")

    lines.extend([
        "",
        "## Counts by Resource Type",
        "",
        "| Resource Type | Total | Retained | Excluded |",
        "|---|---:|---:|---:|",
    ])
    for r in by_type:
        lines.append(f"| {r['resource_type']} | {r['total']} | {r['retained']} | {r['excluded']} |")

    lines.extend([
        "",
        "## Counts by Grade / Level",
        "",
        "| Grade / Level | Total | Retained | Excluded |",
        "|---|---:|---:|---:|",
    ])
    for g in by_grade:
        lines.append(f"| {g['grade']} | {g['total']} | {g['retained']} | {g['excluded']} |")

    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return out_path
