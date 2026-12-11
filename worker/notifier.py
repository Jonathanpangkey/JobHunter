"""Sprint 4 Web Push Notifier: Sends VAPID push alerts for high-match jobs."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pywebpush import WebPushException, webpush

from worker.config import WorkerConfig
from worker.storage import PushSubscriptionRecord, StoredJob, create_repository

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("jobhunter.notifier")


def build_push_payload(job: StoredJob) -> str:
    """Build JSON payload consumed by web/public/sw.js push handler."""
    return json.dumps(
        {
            "title": f"{job.match_score}% Match: {job.title}",
            "body": f"{job.company} • {job.location or 'Remote'}",
            "url": "/",
        },
        ensure_ascii=False,
    )


def send_push_notification(
    sub: PushSubscriptionRecord,
    payload: str,
    vapid_private_key: str,
    vapid_subject: str,
) -> None:
    webpush(
        subscription_info={
            "endpoint": sub.endpoint,
            "keys": {"p256dh": sub.p256dh, "auth": sub.auth},
        },
        data=payload,
        vapid_private_key=vapid_private_key,
        vapid_claims={"sub": vapid_subject},
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="AI Job Hunter - Sprint 4 Web Push Notifier")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Log notifications without sending push or marking jobs notified.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = WorkerConfig()
    repo = create_repository(config)
    prefs = repo.get_preferences(config)

    jobs = repo.get_unnotified_high_match_jobs(min_score=prefs.min_alert_score)
    if not jobs:
        logger.info("No new high-match (>=%d) unnotified jobs.", prefs.min_alert_score)
        return 0

    subs = repo.get_push_subscriptions()
    if not subs:
        logger.info("Found %d high-match jobs, but no push_subscriptions registered.", len(jobs))
        return 0

    if not args.dry_run and not config.vapid_private_key:
        logger.error("VAPID_PRIVATE_KEY is missing. Cannot send Web Push notifications.")
        return 1

    notified_ids: list[str] = []
    sent_count = 0

    for job in jobs:
        payload = build_push_payload(job)
        if args.dry_run:
            logger.info("[DRY-RUN] Would notify: %s", payload)
            continue

        job_delivered = False
        for sub in list(subs):
            try:
                send_push_notification(
                    sub=sub,
                    payload=payload,
                    vapid_private_key=config.vapid_private_key,
                    vapid_subject=config.vapid_subject,
                )
                sent_count += 1
                job_delivered = True
            except WebPushException as exc:
                status = getattr(getattr(exc, "response", None), "status_code", None)
                if status in (404, 410):
                    logger.info("Removing expired subscription (%s): %s", status, sub.endpoint[:40])
                    repo.delete_push_subscription(sub.endpoint)
                    subs = [s for s in subs if s.endpoint != sub.endpoint]
                else:
                    logger.warning("Push failed for %s: %s", sub.endpoint[:40], exc)

        if job_delivered:
            notified_ids.append(job.id)

    if notified_ids and not args.dry_run:
        repo.mark_jobs_notified(notified_ids)

    logger.info(
        "Notifier complete | jobs=%d | deliveries=%d | marked_notified=%d",
        len(jobs),
        sent_count,
        len(notified_ids),
    )

    if not args.dry_run:
        deleted = repo.cleanup_old_jobs(config.retention_days)
        if deleted > 0:
            logger.info("Auto-cleanup removed %d jobs older than %d days.", deleted, config.retention_days)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

