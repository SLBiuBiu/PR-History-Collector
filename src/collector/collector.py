from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass

from .records import build_record, estimate_embedding_tokens
from .storage import Storage
from .spend_guard import SpendGuard, SpendGuardNotSeeded, SpendLimitExceeded
from .github_client import DiffUnavailable, GitHubClient
from . import metrics, bedrock

NAMESPACE = "PRCollector"
log = logging.getLogger(__name__)


def parse_year(merged_at: str | None, created_at: str | None) -> int:
    src = merged_at or created_at
    if not src:
        return 0
    return int(src[:4])


def should_keep(node: dict, since_iso: str, full_backfill: bool) -> bool:
    if node["state"] != "MERGED":
        return False
    if full_backfill:
        return True
    return (node.get("mergedAt") or "") >= since_iso


def _since_iso(now_iso: str, months: int) -> str:
    now = dt.datetime.fromisoformat(now_iso.replace("Z", "+00:00"))
    since = now - dt.timedelta(days=30 * months)
    return since.isoformat().replace("+00:00", "Z")


@dataclass
class _Stats:
    collected: int = 0
    diff_unavailable: int = 0
    diff_from_files_fallback: int = 0
    repos_failed: int = 0


def _watermark_after_skips(watermark: str | None, skipped_updated: list[str | None]) -> str | None:
    # The next run retries timestamps equal to the watermark.
    if not skipped_updated or any(not updated for updated in skipped_updated):
        return watermark
    return min(skipped_updated)


def _collect_repo(
    cfg, gh: GitHubClient, storage: Storage, guard: SpendGuard, redact_fn, org, repo, since_iso, stats: _Stats
) -> bool:
    """Save a retry checkpoint and return False if any PR was skipped."""
    ckpt = storage.read_checkpoint(org, repo)
    resume_cursor = ckpt["resume_cursor"]
    watermark = ckpt["watermark"]
    log.info("repo_start repo=%s/%s resume_cursor=%s watermark=%s", org, repo, resume_cursor, watermark)
    max_updated = watermark
    reached_seen = False
    pages = 0
    repo_collected = 0
    skipped = 0
    skipped_updated: list[str | None] = []

    for page in gh.iter_pr_pages(org, repo, resume_cursor):
        pages += 1
        for node in page["nodes"]:
            updated = node.get("updatedAt")
            if not cfg.full_backfill and updated and (updated < since_iso or (watermark and updated < watermark)):
                reached_seen = True
                break
            if updated and (max_updated is None or updated > max_updated):
                max_updated = updated
            try:
                if not should_keep(node, since_iso, cfg.full_backfill):
                    continue
                diff_unavailable = False
                try:
                    diff = gh.get_diff(org, repo, node["number"])
                except DiffUnavailable as exc:
                    log.warning("diff_unavailable repo=%s/%s pr=%d reason=%s", org, repo, node["number"], exc.reason)
                    try:
                        diff = gh.get_pull_files_patch(org, repo, node["number"])
                        stats.diff_from_files_fallback += 1
                        log.info("diff_from_files_fallback repo=%s/%s pr=%d", org, repo, node["number"])
                    except DiffUnavailable as fallback_exc:
                        log.warning(
                            "files_patch_unavailable repo=%s/%s pr=%d reason=%s",
                            org,
                            repo,
                            node["number"],
                            fallback_exc.reason,
                        )
                        diff, diff_unavailable = "", True
                record = build_record(node, diff, redact_fn, diff_unavailable=diff_unavailable)
                tokens = estimate_embedding_tokens(org, repo, record)
                year = parse_year(node.get("mergedAt"), node.get("createdAt"))
                storage.write_record(org, repo, year, node["number"], record)
                stats.collected += 1
                repo_collected += 1
                if diff_unavailable:
                    stats.diff_unavailable += 1
                guard.add_tokens(tokens)
            except SpendLimitExceeded:
                raise
            except Exception as exc:
                skipped += 1
                skipped_updated.append(updated)
                log.error(
                    "pr_failed repo=%s/%s pr=%s error=%s: %s",
                    org,
                    repo,
                    node.get("number"),
                    type(exc).__name__,
                    exc,
                )
        if reached_seen:
            break
        # Keep the last complete page as the resume point until all retries are resolved.
        if not skipped:
            storage.write_checkpoint(org, repo, page["pageInfo"]["endCursor"], watermark)

    if skipped:
        new_watermark = _watermark_after_skips(watermark, skipped_updated)
        storage.write_checkpoint(org, repo, None, new_watermark)
        log.info(
            "repo_done repo=%s/%s collected=%d pages=%d watermark=%s",
            org,
            repo,
            repo_collected,
            pages,
            new_watermark,
        )
        return False

    storage.write_checkpoint(org, repo, None, max_updated)
    log.info("repo_done repo=%s/%s collected=%d pages=%d watermark=%s", org, repo, repo_collected, pages, max_updated)
    return True


def run(
    cfg, gh: GitHubClient, storage: Storage, guard: SpendGuard, cw, agent, redact_fn, now_iso: str, *, spend_state
) -> dict:
    """Collect repositories and start ingestion within the configured spend limit.

    Verify pending tokens before collection and only reset them once ingestion starts.
    """
    since_iso = _since_iso(now_iso, cfg.since_months)
    stats = _Stats()
    halted = False
    attempted = False
    job_id = None
    completed = False
    backlog_verified = False
    state_write_failed = False

    try:
        stored = spend_state.read_pending_tokens()
        if guard.tokens < stored:
            raise SpendGuardNotSeeded(
                f"spend guard not seeded from spend state: guard.tokens={guard.tokens} stored={stored}"
            )
        backlog_verified = True
        try:
            guard.check()
            for repo_full in cfg.repos:
                org, repo = repo_full.lower().split("/", 1)
                try:
                    clean = _collect_repo(cfg, gh, storage, guard, redact_fn, org, repo, since_iso, stats)
                except SpendLimitExceeded:
                    raise
                except Exception:
                    stats.repos_failed += 1
                    log.exception("repo_failed repo=%s/%s", org, repo)
                else:
                    if not clean:
                        stats.repos_failed += 1
                        log.error("repo_failed repo=%s/%s reason=pr_skipped", org, repo)
        except SpendLimitExceeded as exc:
            halted = True
            log.warning("spend_halt spent_usd=%.2f", exc.spent_usd)

        if not halted:
            job_id = bedrock.start_ingestion(agent, cfg.kb_id, cfg.kb_data_source_id)
            attempted = True
        completed = True
    finally:
        if backlog_verified:
            pending_tokens = 0 if job_id is not None else guard.tokens
            try:
                spend_state.write_pending_tokens(pending_tokens)
            except Exception:
                log.exception("spend_state_write_failed")
                state_write_failed = True
        run_failed = not completed or stats.repos_failed > 0 or state_write_failed
        ingestion_skipped = attempted and job_id is None
        try:
            metrics.emit_many(
                cw,
                NAMESPACE,
                [
                    ("PRsCollected", float(stats.collected), "Count"),
                    ("PRsDiffUnavailable", float(stats.diff_unavailable), "Count"),
                    ("PRsDiffFromFilesFallback", float(stats.diff_from_files_fallback), "Count"),
                    ("ReposFailed", float(stats.repos_failed), "Count"),
                    ("RunFailed", float(run_failed), "Count"),
                    ("SpendHalt", float(halted), "Count"),
                    ("IngestionSkipped", float(ingestion_skipped), "Count"),
                    ("EmbeddingSpendUSD", guard.spent_usd, "None"),
                ],
            )
        except Exception:
            log.exception("metrics_emit_failed")

    return {
        "collected": stats.collected,
        "diff_unavailable": stats.diff_unavailable,
        "diff_from_files_fallback": stats.diff_from_files_fallback,
        "repos_failed": stats.repos_failed,
        "halted": halted,
        "ingestion_job_id": job_id,
        "ingestion_skipped": ingestion_skipped,
        "run_failed": run_failed,
    }
