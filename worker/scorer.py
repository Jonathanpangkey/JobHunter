"""Sprint 2 AI Scoring Engine (FR-04): Evaluates unscored jobs with Gemini Structured JSON Output."""

from __future__ import annotations

import argparse
import logging
import random
import re
import sys
import time
from pathlib import Path
from typing import Callable

# Allow running directly as `python worker/scorer.py` from repo root
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pydantic import BaseModel, Field

from worker.config import WorkerConfig
from worker.storage import StoredJob, UserPreferences, create_repository

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("jobhunter.scorer")

MAX_DESCRIPTION_CHARS = 6000

SYSTEM_PROMPT = """You are a strict, realistic technical career advisor evaluating job postings against a candidate's CV and target criteria.

Scoring rubric for match_score (0-100):
- 85-100: Strong match on role, core tech stack, seniority, and location/remote fit.
- 70-84: Good match with minor skill gaps or slight scope differences.
- 50-69: Partial match; missing several key requirements or mismatched seniority/location.
- 0-49: Weak match or wrong domain/stack.

Rules:
- Be concise and evidence-based; only cite skills present in the job posting or CV.
- Flag red_flags such as vague responsibilities, unrealistic stack expectations, unpaid/commission-only, onsite mismatch, or mismatched seniority.
- Write `summary` in exactly 2 concise sentences explaining why this job fits or does not fit the candidate.
"""


class JobScoreResult(BaseModel):
    """Structured JSON output schema enforced by Gemini API (FR-04)."""

    match_score: int = Field(ge=0, le=100, description="Overall fit score from 0 to 100.")
    matched_skills: list[str] = Field(
        default_factory=list, description="Candidate skills that match the job requirements."
    )
    missing_skills: list[str] = Field(
        default_factory=list, description="Required job skills missing from the candidate profile."
    )
    red_flags: list[str] = Field(
        default_factory=list, description="Potential concerns or mismatches in the job posting."
    )
    summary: str = Field(
        description="Exactly 2 concise sentences summarizing fit and key takeaways."
    )

    def to_ai_analysis_dict(self) -> dict[str, object]:
        return {
            "matched_skills": self.matched_skills,
            "missing_skills": self.missing_skills,
            "red_flags": self.red_flags,
            "summary": self.summary,
        }


def build_scoring_prompt(job: StoredJob, prefs: UserPreferences) -> str:
    """Build the user prompt combining candidate profile and job posting."""
    desc = (job.description or "").strip()
    if len(desc) > MAX_DESCRIPTION_CHARS:
        desc = desc[:MAX_DESCRIPTION_CHARS] + "\n...[truncated]"
    if not desc:
        desc = "(No full description provided by job board; evaluate using title, company, and location.)"

    return (
        "=== CANDIDATE PROFILE ===\n"
        f"CV Summary: {prefs.cv_summary or '(Not provided)'}\n"
        f"Target Roles: {', '.join(prefs.target_roles)}\n"
        f"Preferred Locations: {', '.join(prefs.locations)}\n"
        f"Excluded Keywords: {', '.join(prefs.excluded_keywords)}\n\n"
        "=== JOB POSTING ===\n"
        f"Title: {job.title}\n"
        f"Company: {job.company}\n"
        f"Location: {job.location}\n"
        f"Source: {job.source}\n"
        f"Description:\n{desc}\n"
    )


def _is_retryable_error(exc: Exception) -> bool:
    """Detect HTTP 429 / quota / 5xx transient errors for exponential backoff."""
    status_code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if status_code in (429, 500, 502, 503, 504):
        return True
    msg = str(exc).lower()
    retry_signals = (
        "429",
        "resource_exhausted",
        "rate limit",
        "too many requests",
        "temporarily unavailable",
        "503",
        "500",
        "deadline exceeded",
    )
    return any(signal in msg for signal in retry_signals)


def score_with_retry(
    call_fn: Callable[[], JobScoreResult],
    *,
    max_retries: int = 4,
    base_backoff_sec: float = 5.0,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> JobScoreResult:
    """Execute a scoring call with exponential backoff + jitter on retryable errors."""
    attempt = 0
    while True:
        try:
            return call_fn()
        except Exception as exc:
            attempt += 1
            if not _is_retryable_error(exc) or attempt > max_retries:
                raise
            wait_sec = base_backoff_sec * (2 ** (attempt - 1)) + random.uniform(0.5, 2.0)
            logger.warning(
                "Retryable API error (attempt %d/%d): %s — backing off %.1fs",
                attempt,
                max_retries,
                exc,
                wait_sec,
            )
            sleep_fn(wait_sec)


class GeminiScorer:
    """Scores jobs using Google Gemini API with Structured JSON Output."""

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-2.5-flash-lite",
        max_retries: int = 4,
    ) -> None:
        if not api_key:
            raise ValueError(
                "GEMINI_API_KEY is missing. Set it in .env (free tier from Google AI Studio) "
                "or run with --mock for offline testing."
            )
        from google import genai
        from google.genai import types

        self._client = genai.Client(api_key=api_key)
        self._types = types
        self.model = model
        self.max_retries = max_retries

    def score_job(self, job: StoredJob, prefs: UserPreferences) -> JobScoreResult:
        prompt = build_scoring_prompt(job, prefs)

        def _invoke() -> JobScoreResult:
            response = self._client.models.generate_content(
                model=self.model,
                contents=prompt,
                config=self._types.GenerateContentConfig(
                    system_instruction=SYSTEM_PROMPT,
                    response_mime_type="application/json",
                    response_schema=JobScoreResult,
                    temperature=0.2,
                ),
            )
            if getattr(response, "parsed", None) is not None:
                parsed = response.parsed
                if isinstance(parsed, JobScoreResult):
                    return parsed
                return JobScoreResult.model_validate(parsed)
            return JobScoreResult.model_validate_json(response.text)

        return score_with_retry(_invoke, max_retries=self.max_retries)


class MockScorer:
    """Deterministic offline scorer for local pipeline verification without API calls."""

    def score_job(self, job: StoredJob, prefs: UserPreferences) -> JobScoreResult:
        text = f"{job.title} {job.description}".lower()
        cv_tokens = set(re.findall(r"[a-z0-9+#.-]{2,}", prefs.cv_summary.lower()))
        candidate_skills = [
            s
            for s in ("python", "typescript", "react", "next.js", "postgresql", "sql", "docker", "aws")
            if s in cv_tokens or s in prefs.cv_summary.lower()
        ]
        matched = [s for s in candidate_skills if s in text]
        role_hit = any(r.lower() in job.title.lower() for r in prefs.target_roles)
        score = min(95, 45 + (25 if role_hit else 0) + len(matched) * 8)
        red_flags = [] if job.description else ["Job description missing from feed"]
        return JobScoreResult(
            match_score=score,
            matched_skills=matched or ["general software engineering"],
            missing_skills=[],
            red_flags=red_flags,
            summary=(
                f"[MOCK] {job.title} at {job.company} scored {score}/100 based on title and keyword overlap. "
                "Replace --mock with a real GEMINI_API_KEY for full semantic evaluation."
            ),
        )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="AI Job Hunter - Sprint 2 AI Scorer")
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Max unscored jobs to evaluate in this run (default from env: 25).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Evaluate jobs and log results without updating the database.",
    )
    parser.add_argument(
        "--mock",
        action="store_true",
        help="Use offline mock scorer (no Gemini API call) to test the DB pipeline.",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=-1.0,
        help="Seconds to sleep between Gemini API requests (default from env: 4.5).",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = WorkerConfig()
    repo = create_repository(config)
    prefs = repo.get_preferences(config)

    batch_size = args.limit if args.limit > 0 else config.scorer_batch_size
    delay_sec = args.delay if args.delay >= 0 else (0.0 if args.mock else config.scorer_delay_sec)

    unscored = repo.get_unscored_jobs(limit=batch_size)
    if not unscored:
        logger.info("No unscored jobs found (backend=%s). Nothing to do.", repo.backend_name)
        return 0

    scorer: GeminiScorer | MockScorer
    if args.mock:
        scorer = MockScorer()
        model_label = "mock-offline"
    else:
        scorer = GeminiScorer(
            api_key=config.gemini_api_key,
            model=config.gemini_model,
            max_retries=config.scorer_max_retries,
        )
        model_label = config.gemini_model

    logger.info(
        "Scoring %d unscored jobs | backend=%s | model=%s | dry_run=%s | delay=%.1fs",
        len(unscored),
        repo.backend_name,
        model_label,
        args.dry_run,
        delay_sec,
    )

    scored_ok = 0
    failed = 0
    high_matches = 0

    for idx, job in enumerate(unscored):
        try:
            result = scorer.score_job(job, prefs)
            if not args.dry_run:
                repo.update_job_score(job.id, result.match_score, result.to_ai_analysis_dict())
            scored_ok += 1
            if result.match_score >= prefs.min_alert_score:
                high_matches += 1
            logger.info(
                "[%d/%d] %3d/100 | %s @ %s (%s)",
                idx + 1,
                len(unscored),
                result.match_score,
                job.title,
                job.company,
                job.source,
            )
        except Exception as exc:
            failed += 1
            logger.error(
                "[%d/%d] Failed scoring %r @ %r: %s",
                idx + 1,
                len(unscored),
                job.title,
                job.company,
                exc,
            )

        if idx < len(unscored) - 1 and delay_sec > 0:
            time.sleep(delay_sec)

    logger.info(
        "Scoring complete | scored=%d | high_match(>=%d)=%d | failed=%d",
        scored_ok,
        prefs.min_alert_score,
        high_matches,
        failed,
    )
    return 0 if scored_ok > 0 or failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

