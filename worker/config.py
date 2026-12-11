"""Configuration loader for the AI Job Hunter worker."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


def _parse_csv_env(name: str, default: list[str]) -> list[str]:
    raw = os.getenv(name, "").strip()
    if not raw:
        return list(default)
    return [item.strip() for item in raw.split(",") if item.strip()]


@dataclass
class WorkerConfig:
    supabase_url: str = field(default_factory=lambda: os.getenv("SUPABASE_URL", "").strip())
    supabase_service_role_key: str = field(
        default_factory=lambda: os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    )
    storage_backend: str = field(
        default_factory=lambda: os.getenv("STORAGE_BACKEND", "auto").strip().lower()
    )
    local_db_path: Path = field(
        default_factory=lambda: PROJECT_ROOT / os.getenv("LOCAL_DB_PATH", "worker/local_jobs.db")
    )

    # Default search criteria (used when DB has no user_preferences row)
    target_roles: list[str] = field(
        default_factory=lambda: _parse_csv_env(
            "SCRAPER_TARGET_ROLES", ["Software Engineer", "Full Stack Engineer"]
        )
    )
    locations: list[str] = field(
        default_factory=lambda: _parse_csv_env("SCRAPER_LOCATIONS", ["Jakarta", "Remote"])
    )
    excluded_keywords: list[str] = field(
        default_factory=lambda: _parse_csv_env(
            "SCRAPER_EXCLUDED_KEYWORDS", ["intern", "internship", "magang", "unpaid"]
        )
    )
    sites: list[str] = field(
        default_factory=lambda: _parse_csv_env("SCRAPER_SITES", ["linkedin", "indeed"])
    )
    country_indeed: str = field(
        default_factory=lambda: os.getenv("SCRAPER_COUNTRY_INDEED", "Indonesia").strip()
    )
    hours_old: int = field(default_factory=lambda: int(os.getenv("SCRAPER_HOURS_OLD", "24")))
    results_wanted: int = field(
        default_factory=lambda: int(os.getenv("SCRAPER_RESULTS_WANTED", "20"))
    )
    min_jitter_sec: float = field(
        default_factory=lambda: float(os.getenv("SCRAPER_MIN_JITTER_SEC", "2"))
    )
    max_jitter_sec: float = field(
        default_factory=lambda: float(os.getenv("SCRAPER_MAX_JITTER_SEC", "5"))
    )

    # AI Scoring (Sprint 2 - Gemini API Free Tier)
    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", "").strip())
    gemini_model: str = field(
        default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
    )
    scorer_batch_size: int = field(
        default_factory=lambda: int(os.getenv("SCORER_BATCH_SIZE", "25"))
    )
    scorer_delay_sec: float = field(
        default_factory=lambda: float(os.getenv("SCORER_DELAY_SEC", "4.5"))
    )
    scorer_max_retries: int = field(
        default_factory=lambda: int(os.getenv("SCORER_MAX_RETRIES", "4"))
    )
    user_cv_summary: str = field(
        default_factory=lambda: os.getenv(
            "USER_CV_SUMMARY",
            "Full-stack software engineer experienced with Python, TypeScript, React/Next.js, PostgreSQL, and cloud deployments.",
        ).strip()
    )

    # Web Push (Sprint 4 - VAPID)
    vapid_public_key: str = field(default_factory=lambda: os.getenv("VAPID_PUBLIC_KEY", "").strip())
    vapid_private_key: str = field(
        default_factory=lambda: os.getenv("VAPID_PRIVATE_KEY", "").strip()
    )
    vapid_subject: str = field(
        default_factory=lambda: os.getenv("VAPID_SUBJECT", "mailto:noreply@jobhunter.com").strip()
    )
    retention_days: int = field(
        default_factory=lambda: int(os.getenv("RETENTION_DAYS", "30"))
    )

    @property
    def use_supabase(self) -> bool:
        if self.storage_backend == "sqlite":
            return False
        if self.storage_backend == "supabase":
            return True
        return bool(self.supabase_url and self.supabase_service_role_key)

