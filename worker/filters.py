"""Deduplication hashing (FR-02) and deterministic pre-filtering (FR-03)."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass

_WHITESPACE_RE = re.compile(r"\s+")
_PUNCTUATION_RE = re.compile(r"[^\w\s]", re.UNICODE)

# Non-Latin scripts that indicate non-English / non-Indonesian postings (CJK, Cyrillic, Arabic, Thai, Hangul, Devanagari)
_NON_LATIN_SCRIPT_RE = re.compile(
    r"[\u0400-\u04FF\u0600-\u06FF\u0900-\u097F\u0E00-\u0E7F\u3040-\u30FF\u4E00-\u9FFF\uAC00-\uD7AF]"
)


def normalize_text(value: str | None) -> str:
    """Lowercase, strip accents/punctuation, and collapse whitespace for stable hashing."""
    if not value:
        return ""
    text = unicodedata.normalize("NFKC", str(value)).lower()
    text = _PUNCTUATION_RE.sub(" ", text)
    text = _WHITESPACE_RE.sub(" ", text).strip()
    return text


def compute_job_hash(company: str | None, title: str | None, location: str | None) -> str:
    """Generate deterministic SHA-256 hash from company + normalized_title + location (FR-02)."""
    key = "|".join(
        [
            normalize_text(company),
            normalize_text(title),
            normalize_text(location),
        ]
    )
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class PreFilterResult:
    passed: bool
    reason: str | None = None


def should_keep_job(
    *,
    title: str,
    company: str,
    location: str,
    description: str,
    apply_url: str,
    excluded_keywords: list[str],
    reject_non_latin_titles: bool = True,
) -> PreFilterResult:
    """Deterministic rule-based pre-filter before DB insert / LLM scoring (FR-03).

    Checks:
    1. Required fields (title, company, apply_url) must be present.
    2. Title must not be dominated by non-Latin scripts (saves LLM quota on irrelevant languages).
    3. Negative / excluded keywords checked via word-boundary regex against title + description.
    """
    if not title or not title.strip():
        return PreFilterResult(False, "missing_title")
    if not company or not company.strip():
        return PreFilterResult(False, "missing_company")
    if not apply_url or not apply_url.strip():
        return PreFilterResult(False, "missing_apply_url")

    if reject_non_latin_titles:
        non_latin_chars = len(_NON_LATIN_SCRIPT_RE.findall(title))
        if non_latin_chars >= 3:
            return PreFilterResult(False, "non_latin_language_title")

    searchable_title = title.lower()
    searchable_full = f"{title}\n{description or ''}".lower()

    for kw in excluded_keywords:
        cleaned = kw.strip().lower()
        if not cleaned:
            continue
        pattern = re.compile(rf"(?<!\w){re.escape(cleaned)}(?!\w)", re.IGNORECASE)
        if pattern.search(searchable_title):
            return PreFilterResult(False, f"excluded_keyword_title:{cleaned}")
        # For longer negative keywords (>= 4 chars), also check description
        if len(cleaned) >= 4 and pattern.search(searchable_full):
            return PreFilterResult(False, f"excluded_keyword_desc:{cleaned}")

    return PreFilterResult(True, None)

