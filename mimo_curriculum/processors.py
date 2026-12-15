"""Phase 2: Resource-specific ingestion processors with strict authorization & status tracking."""

import hashlib
import re
import sqlite3
from dataclasses import dataclass
from typing import Callable, Optional


VALID_STATUSES = {
    "Pending",
    "Accessible",
    "Processing",
    "Processed",
    "Failed",
    "Restricted",
    "Unsupported",
    "Permission required",
}

VTT_SRT_TS_RE = re.compile(
    r"^(?:\d{2}:)?(\d{2}:\d{2})(?:[.,]\d{3})?\s*-->\s*(?:\d{2}:)?\d{2}:\d{2}(?:[.,]\d{3})?"
)
PAGE_HEADER_RE = re.compile(r"^---\s*Page\s*(\d+)\s*---$", re.IGNORECASE)


@dataclass
class ProcessResult:
    status: str
    extracted_text: Optional[str] = None
    content_hash: Optional[str] = None
    error_detail: Optional[str] = None


class BaseResourceProcessor:
    supported_types: tuple[str, ...] = ()

    def normalize_content(self, raw_content: str) -> str:
        return raw_content.strip()

    def process(
        self,
        resource_row: sqlite3.Row,
        authorized_fetcher: Optional[Callable[[str, str], str]] = None,
    ) -> ProcessResult:
        cls = resource_row["classification"]
        if cls != "valid_http_url":
            if cls == "invalid_value":
                return ProcessResult(status="Failed", error_detail="Invalid resource value")
            return ProcessResult(status="Unsupported", error_detail=f"Non-URL classification: {cls}")

        url = (resource_row["raw_value"] or "").strip()
        if not url:
            return ProcessResult(status="Unsupported", error_detail="Empty URL")

        # Never assume a URL grants permission to copy its contents
        if not resource_row["content_import_authorized"]:
            return ProcessResult(
                status="Permission required",
                error_detail=(
                    f"Content import not authorized for {resource_row['platform']} URL; "
                    "metadata preserved without downloading copyrighted content."
                ),
            )

        if authorized_fetcher is None:
            return ProcessResult(
                status="Accessible",
                error_detail="Authorized for ingestion; awaiting content fetcher execution.",
            )

        try:
            raw_text = authorized_fetcher(url, resource_row["resource_type"])
        except PermissionError as exc:
            return ProcessResult(status="Restricted", error_detail=str(exc))
        except Exception as exc:
            return ProcessResult(status="Failed", error_detail=str(exc))

        if not raw_text or not raw_text.strip():
            return ProcessResult(status="Failed", error_detail="Empty extracted content")

        normalized = self.normalize_content(raw_text)
        if not normalized:
            return ProcessResult(status="Failed", error_detail="Empty normalized content")

        digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
        return ProcessResult(status="Processed", extracted_text=normalized, content_hash=digest)


class PdfAndFlipbookProcessor(BaseResourceProcessor):
    supported_types = (
        "flipbook",
        "workbook",
        "hpc",
        "question-paper",
        "test-paper-solution",
        "detailed-solution",
    )

    def normalize_content(self, raw_content: str) -> str:
        """Preserve page numbers from form-feeds (\f), '--- Page N ---', or '[Page N]'."""
        if "\f" in raw_content:
            pages = raw_content.split("\f")
            out = []
            for p_idx, page_txt in enumerate(pages, start=1):
                for ln in page_txt.splitlines():
                    s = ln.strip()
                    if s:
                        out.append(s if s.startswith("[Page") else f"[Page {p_idx}] {s}")
            return "\n".join(out)

        out = []
        current_page = None
        for ln in raw_content.splitlines():
            s = ln.strip()
            if not s:
                continue
            m = PAGE_HEADER_RE.match(s)
            if m:
                current_page = m.group(1)
                continue
            if current_page and not s.lower().startswith("[page"):
                out.append(f"[Page {current_page}] {s}")
            else:
                out.append(s)
        return "\n".join(out)


class WorksheetAndLessonPlanProcessor(BaseResourceProcessor):
    supported_types = ("worksheet", "lesson-plan")


class VideoTranscriptProcessor(BaseResourceProcessor):
    supported_types = ("video", "vimeo")

    def normalize_content(self, raw_content: str) -> str:
        """Convert VTT/SRT or timestamped transcripts into [MM:SS]-prefixed lines."""
        out = []
        current_ts = None
        for ln in raw_content.splitlines():
            s = ln.strip()
            if not s or s.upper() == "WEBVTT" or s.isdigit():
                continue
            m = VTT_SRT_TS_RE.match(s)
            if m:
                current_ts = m.group(1)
                continue
            if current_ts and not s.startswith("["):
                out.append(f"[{current_ts}] {s}")
            else:
                out.append(s)
        return "\n".join(out)


class AudioTranscriptionProcessor(VideoTranscriptProcessor):
    supported_types = ("audio",)


class TextDocumentProcessor(BaseResourceProcessor):
    supported_types = ("qr-code",)


PROCESSORS: dict[str, BaseResourceProcessor] = {}
for _proc in (
    PdfAndFlipbookProcessor(),
    WorksheetAndLessonPlanProcessor(),
    VideoTranscriptProcessor(),
    AudioTranscriptionProcessor(),
    TextDocumentProcessor(),
):
    for _t in _proc.supported_types:
        PROCESSORS[_t] = _proc


def get_processor(resource_type: str) -> BaseResourceProcessor:
    return PROCESSORS.get(resource_type, TextDocumentProcessor())


def run_resource_ingestion(
    conn: sqlite3.Connection,
    limit: Optional[int] = None,
    authorized_fetcher: Optional[Callable[[str, str], str]] = None,
) -> dict[str, int]:
    """Process pending resources without bypassing restrictions or losing reused URLs."""
    query = (
        "SELECT id, resource_type, raw_value, classification, platform, "
        "content_import_authorized, processing_status "
        "FROM resources WHERE processing_status IN ('Pending', 'Accessible')"
    )
    if limit is not None:
        query += f" LIMIT {int(limit)}"

    rows = conn.execute(query).fetchall()
    summary: dict[str, int] = {}

    for row in rows:
        url = (row["raw_value"] or "").strip()
        # Reuse cached result for authorized URLs without re-fetching
        if row["content_import_authorized"] and url:
            cached = conn.execute(
                "SELECT extracted_text, content_hash, status, error_detail "
                "FROM url_content_cache WHERE url = ?",
                (url,),
            ).fetchone()
            if cached and cached["status"] == "Processed" and cached["extracted_text"]:
                conn.execute(
                    "UPDATE resources SET processing_status = 'Processed', "
                    "extracted_text = ?, content_hash = ?, error_detail = NULL, "
                    "updated_at = datetime('now') WHERE id = ?",
                    (cached["extracted_text"], cached["content_hash"], row["id"]),
                )
                summary["Processed"] = summary.get("Processed", 0) + 1
                continue
            if cached and cached["status"] == "Restricted":
                conn.execute(
                    "UPDATE resources SET processing_status = 'Restricted', "
                    "error_detail = ?, updated_at = datetime('now') WHERE id = ?",
                    (cached["error_detail"], row["id"]),
                )
                summary["Restricted"] = summary.get("Restricted", 0) + 1
                continue

        conn.execute(
            "UPDATE resources SET processing_status = 'Processing', updated_at = datetime('now') WHERE id = ?",
            (row["id"],),
        )
        proc = get_processor(row["resource_type"])
        result = proc.process(row, authorized_fetcher=authorized_fetcher)
        assert result.status in VALID_STATUSES

        # Never mark Processed unless extracted_text is non-empty
        if result.status == "Processed" and not (result.extracted_text and result.extracted_text.strip()):
            result = ProcessResult(status="Failed", error_detail="Invariant violation: empty text")

        conn.execute(
            "UPDATE resources SET processing_status = ?, extracted_text = ?, "
            "content_hash = ?, error_detail = ?, updated_at = datetime('now') WHERE id = ?",
            (result.status, result.extracted_text, result.content_hash, result.error_detail, row["id"]),
        )

        if result.status in ("Processed", "Restricted") and url:
            conn.execute(
                "INSERT OR REPLACE INTO url_content_cache "
                "(url, platform, extracted_text, content_hash, status, error_detail) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (url, row["platform"], result.extracted_text, result.content_hash, result.status, result.error_detail),
            )

        summary[result.status] = summary.get(result.status, 0) + 1

    conn.commit()
    return summary
