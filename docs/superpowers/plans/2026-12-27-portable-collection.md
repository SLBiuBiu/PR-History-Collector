# Portable collection implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Collect merged GitHub PRs to a local directory without AWS or AI settings, or to S3 with optional managed ingestion.

**Architecture:** Use the same record writer and pagination logic across providers. A synchronous local worker runs one repository job at a time and records its status. A paid Bedrock run retains the original shared spend guard and global lock in addition to repository exclusion.

**Tech Stack:** Python 3.12, typed protocols, POSIX file locks, boto3, pytest, respx, uv.

---

Each task starts with a failing offline test, ends with a focused green suite, Ruff, a redacted Gitleaks scan of changed files and a local commit. Run sequentially. Keep synthetic test data in temporary directories. Do not publish or contact a live service.

### Task 1 — Shared storage and exclusion

- [ ] Create tests/providers/test_storage_contract.py. Run `uv run --offline --frozen pytest -q tests/providers/test_storage_contract.py tests/unit/test_storage.py tests/unit/test_run_lock.py` before and after implementation. Verify missing objects, replacement, checkpoint round trips, interrupted writes, symlink and traversal refusal, contention, independent repositories, release on exception and stale S3 lock recovery.
- [ ] Create src/core/{__init__,storage}.py and src/providers/storage/{__init__,filesystem,s3}.py plus src/providers/__init__.py with the following structural contract.

```python
from contextlib import AbstractContextManager
from typing import Protocol

class ObjectStore(Protocol):
    def read(self, key: str) -> bytes | None: ...
    def write(self, key: str, data: bytes, content_type: str) -> None: ...
    def lease(self, org: str, repo: str, run_id: str) -> AbstractContextManager[bool]: ...
```

- [ ] Update pyproject.toml wheel packages to include src/core, src/providers and src/collector. Implement FileStore(root) with safe relative keys, private directories, same-directory atomic replacement after fsync, cleanup and nonblocking flock. Use S3Store(bucket, client) with existing conditional lease helpers and repository-specific keys. Normalize repository case. Reuse existing S3 checkpoint and object keys.
- [ ] Refactor src/collector/storage.py to use ObjectStore for all writes and reads. Add Storage.from_store(store), preserve Storage(bucket, s3_client), record order and content types. Run the identical contract against both adapters with a simulated S3 client. Commit storage adapters.

### Task 2 — Local jobs and collection

- [ ] Create tests/integration/test_worker.py. Exercise synthetic multi-page collection, interrupted write and restart from a new worker, busy repository, independent work, redaction, failure state and safe terminal summaries. Run `uv run --offline --frozen pytest -q tests/integration/test_worker.py tests/integration/test_collector.py`.
- [ ] Add source and worker protocols in src/core/contracts.py and LocalWorker in src/providers/jobs/local.py with src/providers/jobs/__init__.py. Use GitHubClient structurally. Define LocalWorker(store).run(cfg, gh, now_iso) returning a JSON-safe summary including run_failed, collected, repos_failed and repos_locked. Require cfg.repos, cfg.full_backfill and cfg.since_months. Keep state in _runs/<generated-id>.json with running and terminal status, counts and repo names only. Rerunning the CLI resumes from durable checkpoints after interruption.
- [ ] Reuse src/collector/collector.py collection loop for both paths. Skip token estimation and charging when guard is None. Acquire store.lease for each repository and release in all paths. Share the S3 repository lease with managed runs while keeping the outer spend lock. Preserve injected fake storage tests. Avoid raw errors in logs. Verify no failed write advances past uncommitted data, and contention does not produce a false successful completion. Commit worker and tests.

### Task 3 — Configuration, CLI and user documentation

- [ ] Create tests/integration/test_portable_cli.py. Use mocked GitHub HTTP, actual temporary storage and a fake S3 client. Check default and explicit modes, bad configuration before client creation, no AWS SDK construction locally, restart, no ingestion on S3-only runs and retained AWS tests. Run `uv run --offline --frozen pytest -q tests/integration/test_portable_cli.py tests/integration/test_collector_main.py tests/unit/test_config.py`.
- [ ] Update src/collector/config.py and src/collector/__main__.py with a validated portable configuration and factory. Require GitHub App settings and REPOS for portable jobs. Default STORAGE_PROVIDER=filesystem, DATA_DIR=./data and INGESTION_PROVIDER=none. Allow STORAGE_PROVIDER=s3 with S3_BUCKET and optional S3_ENDPOINT_URL. Require explicit storage for ambiguous settings. Preserve legacy AWS invocation with S3_BUCKET and knowledge base configuration when both selectors are absent. Allow explicit bedrock only with AWS S3 and both KB IDs. Reject invalid modes, empty required values, unsupported combinations and unsafe endpoint settings before requests. Do not log raw values.
- [ ] Route portable jobs through LocalWorker and existing GitHub auth. Return nonzero on failures and a JSON summary. Keep pr-collector and module execution. Exclude local data in .gitignore, document configuration, permissions, object layout, retry semantics and limitations in README.md and .env.example. Add provider tests to the normal suite. Commit CLI and docs.
- [ ] Run `uv run --offline --frozen pytest -q`, `uv run --offline --frozen ruff check src tests`, `uv build --offline --wheel` and inspect isolated wheel imports for collector, core.storage, providers.storage.filesystem and providers.jobs.local. Verify a clean checkout, secret scans and no remotes. Record mocked versus live results separately. Defer portal, Compose, vector retrieval and additional AI providers to their approved milestones.
