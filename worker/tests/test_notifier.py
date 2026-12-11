"""Unit tests for Sprint 4: Web Push notifier payload & notified-flag idempotency."""

from __future__ import annotations

import json
from pathlib import Path

from worker.filters import compute_job_hash
from worker.notifier import build_push_payload
from worker.storage import JobRecord, SQLiteJobRepository


def test_build_push_payload_format() -> None:
    repo_job_payload = build_push_payload(
        type(
            "JobStub",
            (),
            {
                "match_score": 92,
                "title": "Senior Full Stack Engineer",
                "company": "Acme",
                "location": "Remote",
            },
        )()
    )
    parsed = json.loads(repo_job_payload)
    assert parsed["title"] == "92% Match: Senior Full Stack Engineer"
    assert parsed["body"] == "Acme • Remote"
    assert parsed["url"] == "/"


def test_sqlite_unnotified_high_match_and_mark_notified(tmp_path: Path) -> None:
    repo = SQLiteJobRepository(tmp_path / "notifier_test.db")
    j1 = JobRecord(
        job_hash=compute_job_hash("Acme", "Full Stack Engineer", "Remote"),
        title="Full Stack Engineer",
        company="Acme",
        location="Remote",
        source="linkedin",
        apply_url="https://example.com/1",
        description="Python + Next.js",
    )
    j2 = JobRecord(
        job_hash=compute_job_hash("Beta", "Junior QA", "Jakarta"),
        title="Junior QA",
        company="Beta",
        location="Jakarta",
        source="indeed",
        apply_url="https://example.com/2",
        description="Manual QA",
    )
    repo.insert_jobs([j1, j2])

    unscored = repo.get_unscored_jobs(limit=10)
    by_title = {j.title: j for j in unscored}
    repo.update_job_score(by_title["Full Stack Engineer"].id, 88, {"summary": "Great fit"})
    repo.update_job_score(by_title["Junior QA"].id, 55, {"summary": "Low fit"})

    high = repo.get_unnotified_high_match_jobs(min_score=80)
    assert len(high) == 1
    assert high[0].title == "Full Stack Engineer"

    repo.mark_jobs_notified([high[0].id])
    assert repo.get_unnotified_high_match_jobs(min_score=80) == []


def test_sqlite_cleanup_old_jobs_keeps_saved_and_applied(tmp_path: Path) -> None:
    import sqlite3
    from datetime import datetime, timedelta, timezone

    db_path = tmp_path / "cleanup_test.db"
    repo = SQLiteJobRepository(db_path)

    jobs = [
        JobRecord(compute_job_hash("A", "Old New", "Remote"), "Old New", "A", "Remote", "indeed", "https://e.com/1", ""),
        JobRecord(compute_job_hash("B", "Old Saved", "Remote"), "Old Saved", "B", "Remote", "indeed", "https://e.com/2", ""),
        JobRecord(compute_job_hash("C", "Old Applied", "Remote"), "Old Applied", "C", "Remote", "indeed", "https://e.com/3", ""),
        JobRecord(compute_job_hash("D", "Recent New", "Remote"), "Recent New", "D", "Remote", "indeed", "https://e.com/4", ""),
    ]
    repo.insert_jobs(jobs)

    old_ts = (datetime.now(timezone.utc) - timedelta(days=45)).isoformat()
    with sqlite3.connect(db_path) as conn:
        conn.execute("UPDATE jobs SET created_at = ? WHERE title LIKE 'Old %'", (old_ts,))
        conn.execute("UPDATE jobs SET status = 'saved' WHERE title = 'Old Saved'")
        conn.execute("UPDATE jobs SET status = 'applied' WHERE title = 'Old Applied'")

    deleted = repo.cleanup_old_jobs(retention_days=30)
    assert deleted == 1
    assert repo.count_jobs() == 3

