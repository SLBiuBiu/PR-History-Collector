"""Run records at `_runs/{run_id}.json`: one JSON object per collector/miner run, read by the portal."""

import datetime as dt
import json
import logging
import math
import os
import re
import secrets
from collections.abc import Callable

from collector.config import ConfigError
from collector.redact import redact

log = logging.getLogger(__name__)

RUNS_PREFIX = "_runs/"
HAIKU_INPUT_USD_PER_M = 0.11
HAIKU_OUTPUT_USD_PER_M = 0.55
DEFAULT_BILLED_MULTIPLIER = 4.25
_ERROR_MAX = 300
# RUN_ID becomes part of an S3 key.
_RUN_ID_RE = re.compile(r"[A-Za-z0-9._-]{1,128}")


def portal_metadata() -> dict[str, str]:
    if os.getenv("TRIGGER") == "portal" and (name := os.getenv("JOB_NAME")):
        return {"job_name": name, "trigger": "portal"}
    return {}


def new_run_id(kind: str, now: dt.datetime, suffix: str | None = None) -> str:
    # Time first so `_runs/` keys list chronologically.
    return f"{now:%Y%m%dT%H%M%SZ}-{kind}-{suffix or secrets.token_hex(3)}"


def billed_multiplier(raw: str | None) -> float:
    if raw is None or not raw.strip():
        return DEFAULT_BILLED_MULTIPLIER
    try:
        value = float(raw)
    except ValueError as exc:
        raise ConfigError(f"BILLED_RATE_MULTIPLIER must be a number, got {raw[:40]!r}") from exc
    if not math.isfinite(value) or value <= 0:
        raise ConfigError(f"BILLED_RATE_MULTIPLIER must be a finite number greater than 0, got {raw[:40]!r}")
    return value


def estimate_haiku_cost(input_tokens: int, output_tokens: int, multiplier: float) -> float:
    list_cost = (input_tokens * HAIKU_INPUT_USD_PER_M + output_tokens * HAIKU_OUTPUT_USD_PER_M) / 1_000_000
    return list_cost * multiplier


class RunRecorder:
    def __init__(
        self,
        s3,
        bucket: str,
        *,
        run_id: str,
        kind: str,
        repos: list[str],
        trigger: str,
        job_name: str,
        now_fn: Callable[[], str],
    ):
        self.s3 = s3
        self.bucket = bucket
        self.run_id = run_id
        self.kind = kind
        self.repos = repos
        self.trigger = trigger
        self.job_name = job_name
        self.now_fn = now_fn
        self.started_at: str | None = None

    def start(self) -> None:
        try:
            self.started_at = self.now_fn()
            self._put(self._record("running", ended_at=None))
        except Exception as exc:
            log.error("run_record_write_failed run_id=%s error=%s", self.run_id, type(exc).__name__)

    def finish(
        self,
        status: str,
        *,
        counts: dict,
        input_tokens: int,
        output_tokens: int,
        est_cost_usd: float | None,
        cost_basis: str,
        error: BaseException | None = None,
    ) -> None:
        try:
            now = self.now_fn()
            if est_cost_usd is not None and not math.isfinite(est_cost_usd):
                log.warning("run_record_non_finite est_cost_usd run_id=%s value=%r", self.run_id, est_cost_usd)
                est_cost_usd = None
            if self.started_at is None:
                self.started_at = now
            record = self._record(
                status,
                ended_at=now,
                counts=counts,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                est_cost_usd=est_cost_usd,
                cost_basis=cost_basis,
                error=redact(f"{type(error).__name__}: {error}")[0][:_ERROR_MAX] if error else None,
            )
            self._put(record)
        except Exception as exc:
            log.error("run_record_write_failed run_id=%s error=%s", self.run_id, type(exc).__name__)

    def _record(self, status: str, **fields) -> dict:
        record = {
            "run_id": self.run_id,
            "kind": self.kind,
            "repos": self.repos,
            "trigger": self.trigger,
            "job_name": self.job_name,
            "status": status,
            "started_at": self.started_at,
            "ended_at": None,
            "counts": {},
            "input_tokens": 0,
            "output_tokens": 0,
            "est_cost_usd": 0.0,
            "cost_basis": None,
            "error": None,
        }
        record.update(fields)
        return record

    def _put(self, record: dict) -> None:
        self.s3.put_object(
            Bucket=self.bucket,
            Key=f"{RUNS_PREFIX}{self.run_id}.json",
            Body=json.dumps(record).encode("utf-8"),
            ContentType="application/json",
        )


def _run_id_from_env(kind: str, now: dt.datetime) -> str:
    raw = os.environ.get("RUN_ID")
    if not raw:
        return new_run_id(kind, now)
    if not _RUN_ID_RE.fullmatch(raw):
        log.warning("RUN_ID ignored: must match [A-Za-z0-9._-]{1,128}")
        return new_run_id(kind, now)
    return raw


def recorder_from_env(s3, bucket: str, kind: str, repos: list[str], now: dt.datetime) -> RunRecorder:
    return RunRecorder(
        s3,
        bucket,
        run_id=_run_id_from_env(kind, now),
        kind=kind,
        repos=repos,
        trigger=os.environ.get("TRIGGER") or "cron",
        job_name=os.environ.get("JOB_NAME") or os.environ.get("HOSTNAME") or "",
        now_fn=lambda: dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z"),
    )
