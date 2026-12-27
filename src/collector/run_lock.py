"""S3 lease lock so a cron run and a portal-started run never collect at the same time."""

import datetime as dt
import json
import logging
from datetime import timedelta

log = logging.getLogger(__name__)

LOCK_KEY = "_checkpoints/_collector.lock"
STALE_AFTER = timedelta(hours=25)
MINER_STALE_AFTER = timedelta(hours=5)


def miner_lock_key(org: str, repo: str) -> str:
    return f"_checkpoints/_miner/{org}/{repo}.lock"


_CONFLICT_CODES = frozenset({"PreconditionFailed", "ConditionalRequestConflict"})


def _is_conflict(exc: Exception) -> bool:
    response = getattr(exc, "response", None) or {}
    code = response.get("Error", {}).get("Code")
    status = response.get("ResponseMetadata", {}).get("HTTPStatusCode")
    return code in _CONFLICT_CODES or status in (409, 412)


def _is_missing(exc: Exception) -> bool:
    response = getattr(exc, "response", None) or {}
    code = response.get("Error", {}).get("Code")
    status = response.get("ResponseMetadata", {}).get("HTTPStatusCode")
    return code in ("NoSuchKey", "404") or status == 404


def _iso(now: dt.datetime) -> str:
    return now.astimezone(dt.timezone.utc).isoformat().replace("+00:00", "Z")


def _is_stale(body: bytes, now: dt.datetime, stale_after: timedelta) -> bool:
    try:
        acquired_at = dt.datetime.fromisoformat(json.loads(body)["acquired_at"].replace("Z", "+00:00"))
        if acquired_at.tzinfo is None:
            acquired_at = acquired_at.replace(tzinfo=dt.timezone.utc)
    except (ValueError, KeyError, TypeError, AttributeError):
        # An unreadable lock can never expire on its own, so it would block every run forever.
        log.warning("collector_lock_unreadable treating as stale")
        return True
    return now - acquired_at > stale_after


def acquire_collector_lock(
    s3,
    bucket: str,
    run_id: str,
    now: dt.datetime,
    stale_after: timedelta = STALE_AFTER,
    key: str = LOCK_KEY,
) -> str | None:
    """Return the lock's ETag, or None when a non-stale run holds it."""
    body = json.dumps({"run_id": run_id, "acquired_at": _iso(now)}).encode("utf-8")
    for _ in range(2):
        try:
            return s3.put_object(Bucket=bucket, Key=key, Body=body, IfNoneMatch="*")["ETag"]
        except Exception as exc:
            if not _is_conflict(exc):
                raise
        try:
            held = s3.get_object(Bucket=bucket, Key=key)
        except Exception as exc:
            if _is_missing(exc):
                continue  # released between the put and the get: try to create it again
            raise
        if not _is_stale(held["Body"].read(), now, stale_after):
            return None
        try:
            taken = s3.put_object(Bucket=bucket, Key=key, Body=body, IfMatch=held["ETag"])
        except Exception as exc:
            if _is_conflict(exc) or _is_missing(exc):
                return None  # another run took it over first
            raise
        log.warning("collector_lock_taken_over run_id=%s", run_id)
        return taken["ETag"]
    return None


def release_collector_lock(s3, bucket: str, etag: str, key: str = LOCK_KEY) -> None:
    try:
        s3.delete_object(Bucket=bucket, Key=key, IfMatch=etag)
    except Exception as exc:
        log.error("collector_lock_release_failed error=%s: %s", type(exc).__name__, exc)
