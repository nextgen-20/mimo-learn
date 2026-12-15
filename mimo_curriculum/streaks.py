"""Real daily streak calculation based on consecutive local calendar days."""

import sqlite3
from datetime import date, timedelta
from typing import Optional

QUALIFYING_EVENT_TYPES = {"completed_lesson", "knowledge_check"}


def compute_streaks(event_dates: list[str], today: Optional[date] = None) -> tuple[int, int, Optional[str]]:
    """Compute (current_streak, best_streak, last_streak_date) from YYYY-MM-DD strings."""
    if not event_dates:
        return 0, 0, None

    ref_today = today or date.today()
    unique_dates = sorted({date.fromisoformat(d) for d in event_dates})

    best_streak = 1
    run = 1
    for i in range(1, len(unique_dates)):
        if unique_dates[i] - unique_dates[i - 1] == timedelta(days=1):
            run += 1
            if run > best_streak:
                best_streak = run
        else:
            run = 1

    last_date = unique_dates[-1]
    if (ref_today - last_date) > timedelta(days=1):
        current_streak = 0
    else:
        current_streak = 1
        for i in range(len(unique_dates) - 1, 0, -1):
            if unique_dates[i] - unique_dates[i - 1] == timedelta(days=1):
                current_streak += 1
            else:
                break

    return current_streak, best_streak, last_date.isoformat()


def refresh_profile_streaks(conn: sqlite3.Connection, today: Optional[date] = None, student_id: int = 1) -> dict:
    """Recompute streaks from streak_events and persist to student_profiles."""
    rows = conn.execute(
        "SELECT event_date FROM streak_events WHERE student_id = ? ORDER BY event_date ASC",
        (student_id,),
    ).fetchall()
    dates = [r["event_date"] for r in rows]
    current_streak, best_streak, last_date = compute_streaks(dates, today=today)

    # Preserve historical best_streak if it was higher
    existing = conn.execute("SELECT best_streak FROM student_profiles WHERE id = ?", (student_id,)).fetchone()
    if existing and existing["best_streak"] > best_streak:
        best_streak = existing["best_streak"]

    conn.execute(
        "UPDATE student_profiles SET current_streak = ?, best_streak = ?, last_streak_date = ? WHERE id = ?",
        (current_streak, best_streak, last_date, student_id),
    )
    conn.commit()
    return {
        "current_streak": current_streak,
        "best_streak": best_streak,
        "last_streak_date": last_date,
    }


def record_qualifying_streak_activity(
    conn: sqlite3.Connection,
    event_type: str,
    reference_id: Optional[int] = None,
    local_date: Optional[date] = None,
    student_id: int = 1,
) -> dict:
    """Record at most one qualifying streak event per local calendar day."""
    if event_type not in QUALIFYING_EVENT_TYPES:
        raise ValueError(f"Non-qualifying streak event type: {event_type!r}")

    day = local_date or date.today()
    day_str = day.isoformat()

    # INSERT OR IGNORE enforces 1 qualifying event per calendar day (prevents duplicate counting)
    conn.execute(
        "INSERT OR IGNORE INTO streak_events (student_id, event_date, event_type, reference_id) VALUES (?, ?, ?, ?)",
        (student_id, day_str, event_type, reference_id),
    )
    conn.commit()
    return refresh_profile_streaks(conn, today=day, student_id=student_id)
