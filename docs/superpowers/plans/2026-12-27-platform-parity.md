# Platform parity implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Close the remaining workflow gaps in the public migration while keeping the private project untouched.

**Architecture:** Extend the existing portal, CLI and provider boundaries. New network access and cloud resources require explicit configuration. Preserve approval integrity and repository isolation across all readers.

**Tech Stack:** Python 3.12, uv, SQLite, FastAPI, MCP, GitHub Actions, Helm, Compose and Terraform.

---

Use an isolated branch from 2ca58fa. Work only in this independent checkout. The examples below describe synthetic test assertions. Use the named test suites and their fixtures. Keep checks sequential, foreground and time bounded. Each task includes specification review and independent quality review before proceeding.

### Task 1 — Shared registry, repository lifecycle and dashboard

**Files** — src/portal/{state,api,jobs,kubernetes,reports}.py, src/portal/static/{console.js,index.html}, src/core/registry.py, src/portal/worker.py, src/mcp_server/server.py, deploy/helm/pr-history-collector/templates/, deploy/terraform/aws/roles.tf, docs/development/portal-api.md

- [x] Add regression cases in tests/integration/test_portal_api.py tests/integration/test_kubernetes.py tests/unit/test_mcp.py tests/integration/test_helm.py. Include denied and interrupted operations alongside the happy path.

```python
assert statuses == ["pending_backfill", "pending_backfill", "active"]
```

- [x] Run `uv run --offline --frozen --all-extras pytest -q tests/integration/test_portal_api.py tests/integration/test_kubernetes.py tests/unit/test_mcp.py tests/integration/test_helm.py` and confirm the new behavior fails before implementation.
- [x] Keep the portal authoritative. Newly requested backfills enter pending, stay pending after failure, become active on proven success (local and Kubernetes), and can be retried. Keep existing entries active and reject stale completion after removal/re-add. Show state, PR count, latest collection and mining status, rule status per repository.
- [x] Add an opt-in shared active repository snapshot in history storage, with mining flags, for scheduled collection/mining and MCP. Validate every load, intersect explicit REPOS as an operator ceiling, fail closed on missing or invalid data. Ensure removals and disabled mining propagate, handle publication failure with visible retry. Supply a runnable scheduled worker and Helm integration plus narrowly scoped IAM. Document refresh semantics, single writer and recovery.
- [x] Repeat `uv run --offline --frozen --all-extras pytest -q tests/integration/test_portal_api.py tests/integration/test_kubernetes.py tests/unit/test_mcp.py tests/integration/test_helm.py`. Expect all cases to pass. Run `uv run --offline --frozen --all-extras ruff check src tests` and `git diff --check`. Expect no findings.
- [x] Stage only this task's files and run `git commit -m "Shared registry, repository lifecycle and dashboard"`. Resolve both review stages before marking complete.

### Task 2 — Search and review coverage

**Files** — src/mcp_server/{server,review}.py, src/review_advisor/advisor.py, .github/workflows/pr-review-advisor.yml, docs/providers.md

- [x] Add regression cases in tests/unit/test_mcp.py tests/unit/test_advisor.py. Include denied and interrupted operations alongside the happy path.

```python
assert {hit["repo"] for hit in hits} == {"org/a", "org/b"}
```

- [x] Run `uv run --offline --frozen --all-extras pytest -q tests/unit/test_mcp.py tests/unit/test_advisor.py` and confirm the new behavior fails before implementation.
- [x] Allow omitted repo in search_pr_history to search across only explicitly authorized repositories. Use bounded queries, deterministic ranking, deduplication by repo and number and global response limits. Preserve one-repo semantics and respect registry restrictions.
- [x] Add opt-in expanded advisor review with paginated file patches, split oversized patches safely, redacted commit summaries and similar PR review context. Keep same-repo scope and approved guidance mandatory for findings, validate line locations, avoid arbitrary agent execution. Preserve default bounded mode. Report truncation, missing patches and partial failures explicitly. Bound total calls and costs, update cache identity and regenerate embedded workflow. Test >10 files, large patches, redaction, untrusted data and limits.
- [x] Repeat `uv run --offline --frozen --all-extras pytest -q tests/unit/test_mcp.py tests/unit/test_advisor.py`. Expect all cases to pass. Run `uv run --offline --frozen --all-extras ruff check src tests` and `git diff --check`. Expect no findings.
- [x] Stage only this task's files and run `git commit -m "Search and review coverage"`. Resolve both review stages before marking complete.

### Task 3 — Mining telemetry, compatibility and budgets

**Files** — src/rules_miner/{__main__,mining,reporting,rules_store}.py, src/collector/kb_doc.py, deploy/terraform/aws/{main.tf,tests/stack.tftest.hcl}, docs/{mining,migration}.md

- [x] Add regression cases in tests/integration/test_rules_miner.py tests/unit/test_kb_doc.py. Include denied and interrupted operations alongside the happy path.

```python
assert {"MinerSpendUSD","BatchesFailed","MinerSkippedLocked"} <= observed_metrics
```

- [x] Run `uv run --offline --frozen --all-extras pytest -q tests/integration/test_rules_miner.py tests/unit/test_kb_doc.py` and confirm the new behavior fails before implementation.
- [x] Restore optional CloudWatch spend, failed batch and skipped lock metrics alongside the halt signal. Keep local jobs offline and metric failures nonfatal. Support optional Bedrock service filtering and forecast alert at 100% in Terraform with mock assertions.
- [x] Preserve atomic candidate publication on partial or empty mining failure. Test successful retry and previous approval survival. Provide explicit local import of legacy rule JSON as a validated unapproved candidate with evidence validation and fresh review hash. Never inherit approvals. Support configurable legacy CI fix marker matching for collection and mining without embedding private identifiers. Document migration and cost differences.
- [x] Repeat `uv run --offline --frozen --all-extras pytest -q tests/integration/test_rules_miner.py tests/unit/test_kb_doc.py`. Expect all cases to pass. Run `uv run --offline --frozen --all-extras ruff check src tests` and `git diff --check`. Expect no findings.
- [x] Stage only this task's files and run `git commit -m "Mining telemetry, compatibility and budgets"`. Resolve both review stages before marking complete.

### Task 4 — Workspace login and portal handbook

**Files** — src/portal/auth.py, src/portal/static/{console.js,index.html,console.css}, deploy/helm/pr-history-collector/templates/_helpers.tpl, docker-compose.yml, docs/development/portal-api.md, tests/browser_smoke.py

- [x] Add regression cases in tests/integration/test_portal_api.py tests/integration/test_helm.py tests/unit/test_compose.py. Include denied and interrupted operations alongside the happy path.

```python
assert rejected_domain.status_code in (401, 403)
```

- [x] Run `uv run --offline --frozen --all-extras pytest -q tests/integration/test_portal_api.py tests/integration/test_helm.py tests/unit/test_compose.py` and confirm the new behavior fails before implementation.
- [x] Add opt-in Google Workspace OIDC with exact trusted issuer, signed verified email and hosted domain checks, explicit admin email list, allowed domain reader access and rejection tests. Preserve existing local and generic subject allowlists. Document operator settings and provide Compose and Helm paths.
- [x] Extend Help into a navigable embedded handbook covering architecture, setup, collection, mining/approval, MCP/advisor, costs, recovery, deployment, rotation and health checks. Keep it usable on mobile and test navigation.
- [x] Repeat `uv run --offline --frozen --all-extras pytest -q tests/integration/test_portal_api.py tests/integration/test_helm.py tests/unit/test_compose.py`. Expect all cases to pass. Run `uv run --offline --frozen --all-extras ruff check src tests` and `git diff --check`. Expect no findings.
- [x] Stage only this task's files and run `git commit -m "Workspace login and portal handbook"`. Resolve both review stages before marking complete.

### Task 5 — Portable deployment and final coverage

**Files** — deploy/terraform/aws/, deploy/helm/pr-history-collector/, deploy/docker/, docs/{deployment,feature-coverage}.md, README.md

- [x] Add regression cases in tests/integration/test_helm.py tests/unit/test_compose.py. Include denied and interrupted operations alongside the happy path.

```python
assert "portal" in services and "postgres" not in services
```

- [x] Run `uv run --offline --frozen --all-extras pytest -q tests/integration/test_helm.py tests/unit/test_compose.py` and confirm the new behavior fails before implementation.
- [x] Add optional AWS provisioning for DNS, TLS certificate issuance/validation and secret containers with External Secrets wiring. Use operator-supplied zone, private endpoint and workload identity inputs. No secret values in state, no live apply. Cover disabled and enabled plans with Terraform mocks and Helm rendering. Document permissions, order, teardown and remaining prerequisites.
- [x] Provide working Coolify deployment instructions and a tested template with persistent private volumes, external HTTPS origin, secure bootstrap and no public database. Reconcile the coverage guide and README with all delivered behavior and limitations including operator-managed resources.
- [x] Repeat `uv run --offline --frozen --all-extras pytest -q tests/integration/test_helm.py tests/unit/test_compose.py`. Expect all cases to pass. Run `uv run --offline --frozen --all-extras ruff check src tests` and `git diff --check`. Expect no findings.
- [x] Stage only this task's files and run `git commit -m "Portable deployment and final coverage"`. Resolve both review stages before marking complete.

## Release checks

- [x] Run `actionlint`, `helm lint deploy/helm/pr-history-collector`, `terraform -chdir=deploy/terraform/aws fmt -check -recursive` and `terraform -chdir=deploy/terraform/aws test -parallelism=1` after initialization with `-backend=false`. Expect valid workflows and charts and passing mock plans.
- [x] Confirm `gitleaks git --redact --no-banner .` reports no leaks. Review all changes against the coverage guide. The [hosted workflow](../../../.github/workflows/ci.yml) runs the full suite, pgvector, Chrome, dependency audit and packaging on push.
### Post-push verification

Verify the published revision and clean worktrees. Report skipped live integrations and stop temporary processes.
