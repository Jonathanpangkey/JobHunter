"""Sprint 1 Job Collector: Scrapes jobs via python-jobspy, pre-filters, deduplicates, and stores."""

from __future__ import annotations

import argparse
import logging
import random
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

# Allow running directly as `python worker/scrape.py` from repo root
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd
from jobspy import scrape_jobs

from worker.config import WorkerConfig
from worker.filters import compute_job_hash, should_keep_job
from worker.storage import JobRecord, create_repository

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("jobhunter.scrape")


def _clean_str(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and pd.isna(value):
        return ""
    text = str(value).strip()
    return "" if text.lower() in {"nan", "none", "nat"} else text


def _parse_posted_at(value: Any) -> str | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    if isinstance(value, pd.Timestamp):
        if pd.isna(value):
            return None
        dt = value.to_pydatetime()
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.isoformat()
    if isinstance(value, datetime):
        dt = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return dt.isoformat()
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, tzinfo=timezone.utc).isoformat()
    text = _clean_str(value)
    return text or None


def scrape_query(
    *,
    role: str,
    location: str,
    sites: list[str],
    country_indeed: str,
    hours_old: int,
    results_wanted: int,
) -> pd.DataFrame:
    """Run a single python-jobspy query for (role, location)."""
    is_remote = location.strip().lower() == "remote"
    effective_location = "Indonesia" if is_remote else location

    logger.info(
        "Scraping role=%r location=%r (remote=%s) sites=%s hours_old=%d results_wanted=%d",
        role,
        effective_location,
        is_remote,
        sites,
        hours_old,
        results_wanted,
    )
    try:
        df = scrape_jobs(
            site_name=sites,
            search_term=role,
            location=effective_location,
            results_wanted=results_wanted,
            hours_old=hours_old,
            country_indeed=country_indeed,
            is_remote=is_remote,
            linkedin_fetch_description=False,
        )
        if df is None:
            return pd.DataFrame()
        return df
    except Exception as exc:
        logger.warning("Query failed for role=%r location=%r: %s", role, location, exc)
        return pd.DataFrame()


def transform_and_filter(
    df: pd.DataFrame,
    excluded_keywords: list[str],
) -> tuple[list[JobRecord], dict[str, int]]:
    """Convert scraped DataFrame rows into deduplicated, pre-filtered JobRecords."""
    kept: list[JobRecord] = []
    seen_hashes: set[str] = set()
    stats: dict[str, int] = {
        "raw_rows": len(df),
        "filtered_out": 0,
        "in_batch_duplicates": 0,
        "ready_for_db": 0,
    }

    if df.empty:
        return kept, stats

    for _, row in df.iterrows():
        title = _clean_str(row.get("title"))
        company = _clean_str(row.get("company"))
        location = _clean_str(row.get("location"))
        source = _clean_str(row.get("site")) or "unknown"
        apply_url = _clean_str(row.get("job_url_direct")) or _clean_str(row.get("job_url"))
        description = _clean_str(row.get("description"))
        posted_at = _parse_posted_at(row.get("date_posted"))

        check = should_keep_job(
            title=title,
            company=company,
            location=location,
            description=description,
            apply_url=apply_url,
            excluded_keywords=excluded_keywords,
        )
        if not check.passed:
            stats["filtered_out"] += 1
            logger.debug("Filtered out %r @ %r (%s)", title, company, check.reason)
            continue

        job_hash = compute_job_hash(company=company, title=title, location=location)
        if job_hash in seen_hashes:
            stats["in_batch_duplicates"] += 1
            continue
        seen_hashes.add(job_hash)

        kept.append(
            JobRecord(
                job_hash=job_hash,
                title=title,
                company=company,
                location=location,
                source=source,
                apply_url=apply_url,
                description=description,
                posted_at=posted_at,
            )
        )

    stats["ready_for_db"] = len(kept)
    return kept, stats


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="AI Job Hunter - Sprint 1 Job Scraper")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Scrape and filter jobs without writing to the database.",
    )
    parser.add_argument(
        "--sites",
        type=str,
        default="",
        help="Comma-separated job boards (e.g. linkedin,indeed).",
    )
    parser.add_argument(
        "--roles",
        type=str,
        default="",
        help="Override target roles (comma-separated).",
    )
    parser.add_argument(
        "--locations",
        type=str,
        default="",
        help="Override locations (comma-separated).",
    )
    parser.add_argument(
        "--hours-old",
        type=int,
        default=0,
        help="Override max posting age in hours (default from env: 24).",
    )
    parser.add_argument(
        "--results-wanted",
        type=int,
        default=0,
        help="Override results per query (default from env: 20).",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = WorkerConfig()
    repo = create_repository(config)
    prefs = repo.get_preferences(config)

    sites = [s.strip() for s in args.sites.split(",") if s.strip()] if args.sites else config.sites
    roles = (
        [r.strip() for r in args.roles.split(",") if r.strip()]
        if args.roles
        else prefs.target_roles
    )
    locations = (
        [loc.strip() for loc in args.locations.split(",") if loc.strip()]
        if args.locations
        else prefs.locations
    )
    hours_old = args.hours_old if args.hours_old > 0 else config.hours_old
    results_wanted = args.results_wanted if args.results_wanted > 0 else config.results_wanted

    logger.info(
        "Starting scrape | backend=%s | dry_run=%s | roles=%s | locations=%s | sites=%s",
        repo.backend_name,
        args.dry_run,
        roles,
        locations,
        sites,
    )

    frames: list[pd.DataFrame] = []
    queries = [(role, loc) for role in roles for loc in locations]

    for idx, (role, loc) in enumerate(queries):
        df = scrape_query(
            role=role,
            location=loc,
            sites=sites,
            country_indeed=config.country_indeed,
            hours_old=hours_old,
            results_wanted=results_wanted,
        )
        if not df.empty:
            frames.append(df)

        # Anti-blocking random jitter between queries (NFR 1.4)
        if idx < len(queries) - 1:
            delay = random.uniform(config.min_jitter_sec, config.max_jitter_sec)
            logger.info("Sleeping %.1fs (anti-blocking jitter)...", delay)
            time.sleep(delay)

    combined_df = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    records, stats = transform_and_filter(combined_df, prefs.excluded_keywords)

    inserted = 0
    db_duplicates = 0
    if args.dry_run:
        logger.info("Dry-run enabled: skipping database insert.")
    else:
        inserted, db_duplicates = repo.insert_jobs(records)

    total_in_db = repo.count_jobs()
    logger.info(
        "Summary | raw=%d | pre_filtered=%d | in_batch_dup=%d | db_inserted=%d | db_dup=%d | total_in_db=%d",
        stats["raw_rows"],
        stats["filtered_out"],
        stats["in_batch_duplicates"],
        inserted,
        db_duplicates,
        total_in_db,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

