"""End-to-end CLI runner for Mimo curriculum ingestion and validation report."""

import os
from mimo_curriculum.db import apply_migrations, get_connection
from mimo_curriculum.extractor import extract_knowledge_for_processed_resources
from mimo_curriculum.loader import load_v2_manifest
from mimo_curriculum.processors import run_resource_ingestion

WORKSPACE = os.environ.get("MIMO_WORKSPACE") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DB = os.environ.get("MIMO_DB_PATH") or os.path.join(WORKSPACE, "mimo_curriculum.db")
DEFAULT_MANIFEST = os.path.join(WORKSPACE, "curriculum_manifest_v2.json")


def run_pipeline(db_path: str = DEFAULT_DB, manifest_path: str = DEFAULT_MANIFEST) -> dict:
    conn = get_connection(db_path)
    try:
        migrations = apply_migrations(conn)
        load_counts = load_v2_manifest(conn, manifest_path)
        ingestion_summary = run_resource_ingestion(conn, authorized_fetcher=None)
        extracted_count = extract_knowledge_for_processed_resources(conn)

        status_rows = conn.execute(
            "SELECT processing_status, COUNT(*) AS cnt "
            "FROM resources GROUP BY processing_status ORDER BY cnt DESC"
        ).fetchall()
        status_breakdown = {r["processing_status"]: r["cnt"] for r in status_rows}

        db_totals = {
            "grades": conn.execute("SELECT COUNT(*) FROM grades").fetchone()[0],
            "subjects": conn.execute("SELECT COUNT(*) FROM subjects").fetchone()[0],
            "books": conn.execute("SELECT COUNT(*) FROM books").fetchone()[0],
            "canonical_chapters": conn.execute("SELECT COUNT(*) FROM canonical_chapters").fetchone()[0],
            "chapter_source_records": conn.execute("SELECT COUNT(*) FROM chapter_source_records").fetchone()[0],
            "resources": conn.execute("SELECT COUNT(*) FROM resources").fetchone()[0],
            "current_affairs": conn.execute("SELECT COUNT(*) FROM current_affairs").fetchone()[0],
            "extracted_knowledge": conn.execute("SELECT COUNT(*) FROM extracted_knowledge").fetchone()[0],
        }

        return {
            "migrations_applied": migrations,
            "load_counts": load_counts,
            "ingestion_summary": ingestion_summary,
            "extracted_knowledge_added": extracted_count,
            "status_breakdown": status_breakdown,
            "db_totals": db_totals,
        }
    finally:
        conn.close()


if __name__ == "__main__":
    res = run_pipeline()
    print("Migrations applied:", res["migrations_applied"])
    print("DB Totals:", res["db_totals"])
    print("Resource Status Breakdown:", res["status_breakdown"])
    print("Knowledge Items Extracted:", res["extracted_knowledge_added"])
