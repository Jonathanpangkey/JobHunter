"""Database abstraction supporting Supabase (PostgreSQL) and local SQLite fallback."""

from __future__ import annotations

import json
import sqlite3
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from worker.config import WorkerConfig


@dataclass
class UserPreferences:
    cv_summary: str
    target_roles: list[str]
    locations: list[str]
    excluded_keywords: list[str]
    min_alert_score: int = 80


@dataclass
class JobRecord:
    job_hash: str
    title: str
    company: str
    location: str
    source: str
    apply_url: str
    description: str
    posted_at: str | None = None

    def to_db_dict(self) -> dict[str, Any]:
        return {
            "job_hash": self.job_hash,
            "title": self.title,
            "company": self.company,
            "location": self.location,
            "source": self.source,
            "apply_url": self.apply_url,
            "description": self.description,
            "posted_at": self.posted_at,
        }


@dataclass
class StoredJob:
    id: str
    job_hash: str
    title: str
    company: str
    location: str
    source: str
    apply_url: str
    description: str
    match_score: int | None = None
    ai_analysis: dict[str, Any] | None = None


@dataclass
class PushSubscriptionRecord:
    id: str
    endpoint: str
    p256dh: str
    auth: str


class JobRepository(ABC):
    """Repository interface for jobs & user_preferences."""

    backend_name: str = "abstract"

    @abstractmethod
    def get_preferences(self, fallback: WorkerConfig) -> UserPreferences:
        """Load user_preferences from DB or return config fallback."""

    @abstractmethod
    def insert_jobs(self, jobs: list[JobRecord]) -> tuple[int, int]:
        """Insert unique jobs, ignoring duplicates on job_hash.

        Returns:
            (inserted_count, duplicate_count)
        """

    @abstractmethod
    def count_jobs(self) -> int:
        """Return total number of jobs stored."""

    @abstractmethod
    def get_unscored_jobs(self, limit: int = 25) -> list[StoredJob]:
        """Fetch jobs where match_score IS NULL, newest first."""

    @abstractmethod
    def update_job_score(
        self, job_id: str, match_score: int, ai_analysis: dict[str, Any]
    ) -> None:
        """Persist match_score and structured ai_analysis for a job."""

    @abstractmethod
    def get_unnotified_high_match_jobs(self, min_score: int, limit: int = 20) -> list[StoredJob]:
        """Fetch scored jobs with match_score >= min_score and notified = FALSE."""

    @abstractmethod
    def mark_jobs_notified(self, job_ids: list[str]) -> None:
        """Mark jobs as notified = TRUE."""

    @abstractmethod
    def get_push_subscriptions(self) -> list[PushSubscriptionRecord]:
        """Fetch all registered Web Push subscriptions."""

    @abstractmethod
    def delete_push_subscription(self, endpoint: str) -> None:
        """Remove an expired/gone push subscription."""

    @abstractmethod
    def cleanup_old_jobs(self, retention_days: int = 30) -> int:
        """Delete jobs older than retention_days with status in (new, rejected, archived)."""


class SQLiteJobRepository(JobRepository):
    """Local SQLite repository mirroring supabase/migrations/001_initial_schema.sql."""

    backend_name = "sqlite"

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS user_preferences (
                    id TEXT PRIMARY KEY,
                    cv_summary TEXT NOT NULL DEFAULT '',
                    target_roles TEXT NOT NULL DEFAULT '[]',
                    locations TEXT NOT NULL DEFAULT '[]',
                    excluded_keywords TEXT DEFAULT '[]',
                    min_alert_score INTEGER DEFAULT 80,
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY,
                    job_hash TEXT UNIQUE NOT NULL,
                    title TEXT NOT NULL,
                    company TEXT NOT NULL,
                    location TEXT,
                    source TEXT NOT NULL,
                    apply_url TEXT NOT NULL,
                    description TEXT,
                    match_score INTEGER,
                    ai_analysis TEXT,
                    status TEXT DEFAULT 'new',
                    notified INTEGER DEFAULT 0,
                    posted_at TEXT,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS push_subscriptions (
                    id TEXT PRIMARY KEY,
                    endpoint TEXT UNIQUE NOT NULL,
                    p256dh TEXT NOT NULL,
                    auth TEXT NOT NULL,
                    user_agent TEXT,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                );
                """
            )

    def get_preferences(self, fallback: WorkerConfig) -> UserPreferences:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT cv_summary, target_roles, locations, excluded_keywords, min_alert_score "
                "FROM user_preferences ORDER BY updated_at DESC LIMIT 1"
            ).fetchone()
            if not row:
                return UserPreferences(
                    cv_summary=fallback.user_cv_summary,
                    target_roles=list(fallback.target_roles),
                    locations=list(fallback.locations),
                    excluded_keywords=list(fallback.excluded_keywords),
                    min_alert_score=80,
                )
            return UserPreferences(
                cv_summary=row["cv_summary"] or fallback.user_cv_summary,
                target_roles=json.loads(row["target_roles"] or "[]") or list(fallback.target_roles),
                locations=json.loads(row["locations"] or "[]") or list(fallback.locations),
                excluded_keywords=json.loads(row["excluded_keywords"] or "[]"),
                min_alert_score=int(row["min_alert_score"] or 80),
            )

    def insert_jobs(self, jobs: list[JobRecord]) -> tuple[int, int]:
        if not jobs:
            return 0, 0
        inserted = 0
        duplicates = 0
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            for job in jobs:
                cursor = conn.execute(
                    """
                    INSERT OR IGNORE INTO jobs (
                        id, job_hash, title, company, location, source,
                        apply_url, description, posted_at, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(uuid.uuid4()),
                        job.job_hash,
                        job.title,
                        job.company,
                        job.location,
                        job.source,
                        job.apply_url,
                        job.description,
                        job.posted_at,
                        now_iso,
                    ),
                )
                if cursor.rowcount == 1:
                    inserted += 1
                else:
                    duplicates += 1
        return inserted, duplicates

    def count_jobs(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM jobs").fetchone()
            return int(row["cnt"])

    def get_unscored_jobs(self, limit: int = 25) -> list[StoredJob]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, job_hash, title, company, location, source, apply_url, description
                FROM jobs
                WHERE match_score IS NULL
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [
                StoredJob(
                    id=row["id"],
                    job_hash=row["job_hash"],
                    title=row["title"],
                    company=row["company"],
                    location=row["location"] or "",
                    source=row["source"],
                    apply_url=row["apply_url"],
                    description=row["description"] or "",
                )
                for row in rows
            ]

    def update_job_score(
        self, job_id: str, match_score: int, ai_analysis: dict[str, Any]
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE jobs
                SET match_score = ?, ai_analysis = ?
                WHERE id = ?
                """,
                (int(match_score), json.dumps(ai_analysis, ensure_ascii=False), job_id),
            )

    def get_unnotified_high_match_jobs(self, min_score: int, limit: int = 20) -> list[StoredJob]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, job_hash, title, company, location, source, apply_url, description, match_score
                FROM jobs
                WHERE notified = 0 AND match_score IS NOT NULL AND match_score >= ?
                ORDER BY match_score DESC, created_at DESC
                LIMIT ?
                """,
                (min_score, limit),
            ).fetchall()
            return [
                StoredJob(
                    id=row["id"],
                    job_hash=row["job_hash"],
                    title=row["title"],
                    company=row["company"],
                    location=row["location"] or "",
                    source=row["source"],
                    apply_url=row["apply_url"],
                    description=row["description"] or "",
                    match_score=row["match_score"],
                )
                for row in rows
            ]

    def mark_jobs_notified(self, job_ids: list[str]) -> None:
        if not job_ids:
            return
        placeholders = ",".join("?" for _ in job_ids)
        with self._connect() as conn:
            conn.execute(f"UPDATE jobs SET notified = 1 WHERE id IN ({placeholders})", job_ids)

    def get_push_subscriptions(self) -> list[PushSubscriptionRecord]:
        with self._connect() as conn:
            rows = conn.execute("SELECT id, endpoint, p256dh, auth FROM push_subscriptions").fetchall()
            return [
                PushSubscriptionRecord(
                    id=row["id"],
                    endpoint=row["endpoint"],
                    p256dh=row["p256dh"],
                    auth=row["auth"],
                )
                for row in rows
            ]

    def delete_push_subscription(self, endpoint: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM push_subscriptions WHERE endpoint = ?", (endpoint,))

    def cleanup_old_jobs(self, retention_days: int = 30) -> int:
        if retention_days <= 0:
            return 0
        cutoff = (datetime.now(timezone.utc) - timedelta(days=retention_days)).isoformat()
        with self._connect() as conn:
            cursor = conn.execute(
                """
                DELETE FROM jobs
                WHERE created_at < ?
                  AND status IN ('new', 'rejected', 'archived')
                """,
                (cutoff,),
            )
            return int(cursor.rowcount)


class SupabaseJobRepository(JobRepository):
    """Supabase PostgreSQL repository via official supabase-py client."""

    backend_name = "supabase"

    def __init__(self, url: str, service_role_key: str) -> None:
        from supabase import create_client

        self.client = create_client(url, service_role_key)

    def get_preferences(self, fallback: WorkerConfig) -> UserPreferences:
        res = (
            self.client.table("user_preferences")
            .select("cv_summary,target_roles,locations,excluded_keywords,min_alert_score")
            .order("updated_at", desc=True)
            .limit(1)
            .execute()
        )
        rows = res.data or []
        if not rows:
            return UserPreferences(
                cv_summary=fallback.user_cv_summary,
                target_roles=list(fallback.target_roles),
                locations=list(fallback.locations),
                excluded_keywords=list(fallback.excluded_keywords),
                min_alert_score=80,
            )
        row = rows[0]
        return UserPreferences(
            cv_summary=row.get("cv_summary") or fallback.user_cv_summary,
            target_roles=row.get("target_roles") or list(fallback.target_roles),
            locations=row.get("locations") or list(fallback.locations),
            excluded_keywords=row.get("excluded_keywords") or [],
            min_alert_score=int(row.get("min_alert_score") or 80),
        )

    def insert_jobs(self, jobs: list[JobRecord]) -> tuple[int, int]:
        if not jobs:
            return 0, 0
        payload = [job.to_db_dict() for job in jobs]
        # Upsert with ignore_duplicates=True inserts only rows with unseen job_hash
        res = (
            self.client.table("jobs")
            .upsert(payload, on_conflict="job_hash", ignore_duplicates=True)
            .execute()
        )
        inserted = len(res.data or [])
        duplicates = len(jobs) - inserted
        return inserted, duplicates

    def count_jobs(self) -> int:
        res = self.client.table("jobs").select("id", count="exact").limit(1).execute()
        return int(res.count or 0)

    def get_unscored_jobs(self, limit: int = 25) -> list[StoredJob]:
        res = (
            self.client.table("jobs")
            .select("id,job_hash,title,company,location,source,apply_url,description")
            .is_("match_score", "null")
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
        )
        return [
            StoredJob(
                id=row["id"],
                job_hash=row["job_hash"],
                title=row["title"],
                company=row["company"],
                location=row.get("location") or "",
                source=row["source"],
                apply_url=row["apply_url"],
                description=row.get("description") or "",
            )
            for row in (res.data or [])
        ]

    def update_job_score(
        self, job_id: str, match_score: int, ai_analysis: dict[str, Any]
    ) -> None:
        (
            self.client.table("jobs")
            .update({"match_score": int(match_score), "ai_analysis": ai_analysis})
            .eq("id", job_id)
            .execute()
        )

    def get_unnotified_high_match_jobs(self, min_score: int, limit: int = 20) -> list[StoredJob]:
        res = (
            self.client.table("jobs")
            .select("id,job_hash,title,company,location,source,apply_url,description,match_score")
            .eq("notified", False)
            .gte("match_score", min_score)
            .order("match_score", desc=True)
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
        )
        return [
            StoredJob(
                id=row["id"],
                job_hash=row["job_hash"],
                title=row["title"],
                company=row["company"],
                location=row.get("location") or "",
                source=row["source"],
                apply_url=row["apply_url"],
                description=row.get("description") or "",
                match_score=row.get("match_score"),
            )
            for row in (res.data or [])
        ]

    def mark_jobs_notified(self, job_ids: list[str]) -> None:
        if not job_ids:
            return
        self.client.table("jobs").update({"notified": True}).in_("id", job_ids).execute()

    def get_push_subscriptions(self) -> list[PushSubscriptionRecord]:
        res = self.client.table("push_subscriptions").select("id,endpoint,p256dh,auth").execute()
        return [
            PushSubscriptionRecord(
                id=row["id"],
                endpoint=row["endpoint"],
                p256dh=row["p256dh"],
                auth=row["auth"],
            )
            for row in (res.data or [])
        ]

    def delete_push_subscription(self, endpoint: str) -> None:
        self.client.table("push_subscriptions").delete().eq("endpoint", endpoint).execute()

    def cleanup_old_jobs(self, retention_days: int = 30) -> int:
        if retention_days <= 0:
            return 0
        cutoff = (datetime.now(timezone.utc) - timedelta(days=retention_days)).isoformat()
        res = (
            self.client.table("jobs")
            .delete()
            .lt("created_at", cutoff)
            .in_("status", ["new", "rejected", "archived"])
            .execute()
        )
        return len(res.data or [])


def create_repository(config: WorkerConfig) -> JobRepository:
    """Factory that picks Supabase when configured, otherwise local SQLite."""
    if config.use_supabase:
        if not config.supabase_url or not config.supabase_service_role_key:
            raise ValueError(
                "STORAGE_BACKEND=supabase requires SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY."
            )
        return SupabaseJobRepository(config.supabase_url, config.supabase_service_role_key)
    return SQLiteJobRepository(config.local_db_path)

