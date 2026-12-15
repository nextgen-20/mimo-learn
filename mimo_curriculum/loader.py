"""Load curriculum_manifest_v2.json into the normalized Mimo SQLite database."""

import json
import sqlite3


def _initial_status(classification: str) -> str:
    if classification == "valid_http_url":
        return "Pending"
    if classification == "invalid_value":
        return "Failed"
    return "Unsupported"


def load_v2_manifest(conn: sqlite3.Connection, manifest_path: str) -> dict:
    """Idempotently load the v2 JSON manifest into SQLite, preserving all source records."""
    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    if manifest.get("schema_version") != "v2":
        raise ValueError(f"Expected schema_version 'v2', got {manifest.get('schema_version')!r}")

    cur = conn.cursor()
    counts = {
        "grades": 0,
        "subjects": 0,
        "books": 0,
        "canonical_chapters": 0,
        "source_records": 0,
        "resources": 0,
        "current_affairs": 0,
    }

    for g_idx, g_obj in enumerate(manifest.get("classes", [])):
        grade_name = g_obj["class"]
        cur.execute(
            "INSERT OR IGNORE INTO grades (name, sort_order) VALUES (?, ?)",
            (grade_name, g_idx),
        )
        grade_id = cur.execute(
            "SELECT id FROM grades WHERE name = ?", (grade_name,)
        ).fetchone()[0]
        counts["grades"] += 1

        for s_obj in g_obj.get("subjects", []):
            subj_name = s_obj["subject"]
            cur.execute(
                "INSERT OR IGNORE INTO subjects (grade_id, name) VALUES (?, ?)",
                (grade_id, subj_name),
            )
            subj_id = cur.execute(
                "SELECT id FROM subjects WHERE grade_id = ? AND name = ?",
                (grade_id, subj_name),
            ).fetchone()[0]
            counts["subjects"] += 1

            for b_obj in s_obj.get("books", []):
                book_name = b_obj["book"]
                cur.execute(
                    "INSERT OR IGNORE INTO books (subject_id, name) VALUES (?, ?)",
                    (subj_id, book_name),
                )
                book_id = cur.execute(
                    "SELECT id FROM books WHERE subject_id = ? AND name = ?",
                    (subj_id, book_name),
                ).fetchone()[0]
                counts["books"] += 1

                for c_obj in b_obj.get("chapters", []):
                    chap_name = c_obj["chapter"]
                    chap_num = "" if c_obj.get("chapter_number") is None else str(c_obj.get("chapter_number"))
                    orders_json = json.dumps(c_obj.get("chapter_orders", []))
                    src_row_count = c_obj.get("source_row_count", 0)

                    cur.execute(
                        "INSERT OR IGNORE INTO canonical_chapters "
                        "(book_id, chapter_name, chapter_number, chapter_orders_json, source_row_count) "
                        "VALUES (?, ?, ?, ?, ?)",
                        (book_id, chap_name, chap_num, orders_json, src_row_count),
                    )
                    chap_id = cur.execute(
                        "SELECT id FROM canonical_chapters "
                        "WHERE book_id = ? AND chapter_name = ? AND chapter_number = ?",
                        (book_id, chap_name, chap_num),
                    ).fetchone()[0]
                    counts["canonical_chapters"] += 1

                    row_index_to_rec_id = {}
                    for sr in c_obj.get("source_records", []):
                        s_idx = sr["source_row_index"]
                        cur.execute(
                            "INSERT OR IGNORE INTO chapter_source_records "
                            "(canonical_chapter_id, source_row_index, row_order, series, kit_name, sku_name, created_at, source_table) "
                            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                            (
                                chap_id,
                                s_idx,
                                sr.get("row_order"),
                                sr.get("series"),
                                sr.get("kit_name"),
                                sr.get("sku_name"),
                                sr.get("created_at"),
                                sr.get("source_table", "digital_content_repository"),
                            ),
                        )
                        rec_id = cur.execute(
                            "SELECT id FROM chapter_source_records WHERE source_row_index = ?",
                            (s_idx,),
                        ).fetchone()[0]
                        row_index_to_rec_id[s_idx] = rec_id
                        counts["source_records"] += 1

                    for rtype, res_list in c_obj.get("resources", {}).items():
                        for res in res_list:
                            s_idx = res["source_row_index"]
                            rec_id = row_index_to_rec_id[s_idx]
                            cls = res["classification"]
                            status = _initial_status(cls)
                            src_ref = (
                                f"digital_content_repository|row={s_idx}|grade={grade_name}|subject={subj_name}"
                                f"|book={book_name}|chapter={chap_name}|chapter_number={chap_num}|col={res['column']}"
                            )
                            cur.execute(
                                "INSERT OR IGNORE INTO resources "
                                "(canonical_chapter_id, source_record_id, resource_type, column_name, label, "
                                "raw_value, classification, platform, url_reuse_status, url_total_occurrences, "
                                "processing_status, content_import_authorized, source_reference) "
                                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)",
                                (
                                    chap_id,
                                    rec_id,
                                    rtype,
                                    res["column"],
                                    res["label"],
                                    None if res.get("raw_value") is None else str(res.get("raw_value")),
                                    cls,
                                    res.get("platform", "none"),
                                    res.get("url_reuse_status", "not_applicable"),
                                    res.get("url_total_occurrences", 0),
                                    status,
                                    src_ref,
                                ),
                            )
                            counts["resources"] += 1

    for ca in manifest.get("current_affairs", []):
        ca_id = ca.get("id")
        grade = ca["grade"]
        for qkey, qobj in ca.get("quarters", {}).items():
            cls = qobj["classification"]
            status = _initial_status(cls)
            src_ref = f"current_affairs|id={ca_id}|grade={grade}|quarter={qkey}"
            cur.execute(
                "INSERT OR IGNORE INTO current_affairs "
                "(source_id, grade, quarter_key, quarter_label, raw_value, classification, platform, processing_status, source_reference) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    ca_id,
                    grade,
                    qkey,
                    qobj["label"],
                    None if qobj.get("raw_value") is None else str(qobj.get("raw_value")),
                    cls,
                    qobj.get("platform", "none"),
                    status,
                    src_ref,
                ),
            )
            counts["current_affairs"] += 1

    conn.commit()
    return counts
