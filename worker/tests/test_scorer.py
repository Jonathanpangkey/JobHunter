"""Unit tests for Sprint 2: AI scoring schema, retry/backoff, and SQLite score updates."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from worker.filters import compute_job_hash
from worker.scorer import (
    JobScoreResult,
    MockScorer,
    build_scoring_prompt,
    score_with_retry,
)
from worker.storage import JobRecord, SQLiteJobRepository, StoredJob, UserPreferences


def test_job_score_result_schema_validation() -> None:
    res = JobScoreResult(
        match_score=88,
        matched_skills=["Python", "Next.js", "PostgreSQL"],
        missing_skills=["Go"],
        red_flags=[],
        summary="Strong match on core stack and remote flexibility. Minor gap in Go can be learned quickly.",
    )
    analysis = res.to_ai_analysis_dict()
    assert analysis["matched_skills"] == ["Python", "Next.js", "PostgreSQL"]
    assert analysis["missing_skills"] == ["Go"]
    assert analysis["red_flags"] == []
    assert "Strong match" in analysis["summary"]

    with pytest.raises(Exception):
        JobScoreResult(match_score=120, summary="Out of range")


def test_score_with_retry_handles_429_and_recovers() -> None:
    attempts = {"count": 0}
    sleeps: list[float] = []

    def flaky_call() -> JobScoreResult:
        attempts["count"] += 1
        if attempts["count"] < 3:
            raise RuntimeError("HTTP 429 RESOURCE_EXHAUSTED: rate limit exceeded")
        return JobScoreResult(match_score=82, summary="Recovered after retry. Good match.")

    result = score_with_retry(
        flaky_call,
        max_retries=4,
        base_backoff_sec=1.0,
        sleep_fn=lambda s: sleeps.append(s),
    )
    assert result.match_score == 82
    assert attempts["count"] == 3
    assert len(sleeps) == 2
    assert sleeps[1] > sleeps[0]  # exponential backoff increases wait


def test_score_with_retry_does_not_retry_non_retryable_error() -> None:
    attempts = {"count": 0}

    def bad_request() -> JobScoreResult:
        attempts["count"] += 1
        raise ValueError("Invalid API key format")

    with pytest.raises(ValueError):
        score_with_retry(bad_request, max_retries=3, sleep_fn=lambda _: None)
    assert attempts["count"] == 1


def test_sqlite_unscored_fetch_and_update_score(tmp_path: Path) -> None:
    db_path = tmp_path / "scorer_test.db"
    repo = SQLiteJobRepository(db_path)

    job = JobRecord(
        job_hash=compute_job_hash("Acme", "Full Stack Engineer", "Remote"),
        title="Full Stack Engineer",
        company="Acme",
        location="Remote",
        source="linkedin",
        apply_url="https://example.com/job/42",
        description="Looking for Python, TypeScript, Next.js, and PostgreSQL.",
    )
    repo.insert_jobs([job])

    unscored = repo.get_unscored_jobs(limit=10)
    assert len(unscored) == 1
    stored: StoredJob = unscored[0]

    prefs = UserPreferences(
        cv_summary="Python, TypeScript, Next.js, PostgreSQL engineer",
        target_roles=["Full Stack Engineer"],
        locations=["Remote"],
        excluded_keywords=[],
    )
    prompt = build_scoring_prompt(stored, prefs)
    assert "Full Stack Engineer" in prompt
    assert "PostgreSQL" in prompt

    score_res = MockScorer().score_job(stored, prefs)
    repo.update_job_score(stored.id, score_res.match_score, score_res.to_ai_analysis_dict())

    # After scoring, get_unscored_jobs must return empty
    assert repo.get_unscored_jobs(limit=10) == []

    # Verify structured JSON persisted in DB
    conn = sqlite3.connect(db_path)
    row = conn.execute("SELECT match_score, ai_analysis FROM jobs WHERE id = ?", (stored.id,)).fetchone()
    conn.close()
    assert row is not None
    assert row[0] == score_res.match_score
    parsed = json.loads(row[1])
    assert set(parsed.keys()) == {"matched_skills", "missing_skills", "red_flags", "summary"}

