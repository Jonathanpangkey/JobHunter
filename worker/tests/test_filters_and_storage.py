"""Unit tests for Sprint 1: SHA-256 deduplication, deterministic pre-filter, and SQLite idempotency."""

from __future__ import annotations

from pathlib import Path

from worker.filters import compute_job_hash, normalize_text, should_keep_job
from worker.storage import JobRecord, SQLiteJobRepository


def test_job_hash_normalization_is_stable() -> None:
    h1 = compute_job_hash("PT. Contoh Tech!", "Senior Software Engineer (Backend)", "Jakarta, ID")
    h2 = compute_job_hash("pt contoh tech", "  senior   software engineer backend ", "jakarta id")
    assert h1 == h2
    assert len(h1) == 64  # SHA-256 hex digest


def test_job_hash_differs_across_companies() -> None:
    h1 = compute_job_hash("Company A", "Software Engineer", "Jakarta")
    h2 = compute_job_hash("Company B", "Software Engineer", "Jakarta")
    assert h1 != h2


def test_prefilter_rejects_excluded_keywords() -> None:
    res = should_keep_job(
        title="Software Engineer Intern",
        company="Acme",
        location="Jakarta",
        description="Great opportunity",
        apply_url="https://example.com/1",
        excluded_keywords=["intern", "magang"],
    )
    assert not res.passed
    assert res.reason == "excluded_keyword_title:intern"


def test_prefilter_word_boundary_does_not_false_positive() -> None:
    # "international" should NOT match "intern"
    res = should_keep_job(
        title="Software Engineer - International Payments",
        company="Acme",
        location="Jakarta",
        description="Build international payment systems.",
        apply_url="https://example.com/2",
        excluded_keywords=["intern", "magang"],
    )
    assert res.passed


def test_prefilter_rejects_non_latin_title() -> None:
    res = should_keep_job(
        title="シニアソフトウェアエンジニア",
        company="Tokyo Corp",
        location="Remote",
        description="Backend role",
        apply_url="https://example.com/3",
        excluded_keywords=[],
    )
    assert not res.passed
    assert res.reason == "non_latin_language_title"


def test_sqlite_repository_deduplicates_on_reinsert(tmp_path: Path) -> None:
    repo = SQLiteJobRepository(tmp_path / "test_jobs.db")
    job = JobRecord(
        job_hash=compute_job_hash("Acme", "Full Stack Engineer", "Remote"),
        title="Full Stack Engineer",
        company="Acme",
        location="Remote",
        source="linkedin",
        apply_url="https://example.com/job/1",
        description="Python + Next.js",
    )

    inserted1, dup1 = repo.insert_jobs([job])
    assert (inserted1, dup1) == (1, 0)
    assert repo.count_jobs() == 1

    # Re-inserting the exact same job must produce 0 inserts and 1 duplicate
    inserted2, dup2 = repo.insert_jobs([job])
    assert (inserted2, dup2) == (0, 1)
    assert repo.count_jobs() == 1

