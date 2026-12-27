# Portal and Compose implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Run a private, authenticated administration portal on a laptop.

**Architecture:** FastAPI serves a single-origin API and static UI. SQLite persists configuration, users, and job status. A single foreground worker executes fixed commands using the configured providers.

**Tech Stack:** Python 3.12, uv, pytest, Docker Compose, Helm and Terraform.

---

Work in the independent repository only. Review inputs in memory before migration. Use synthetic data, test each behavior before implementation and run focused tests with `uv run --frozen --all-extras pytest -q` and selected paths. Run Ruff, scan changed files, review and commit locally after each task. Run checks sequentially with bounded timeouts.

### Task 1 — Portal API and authentication
- [ ] Add the portal extra, package src/portal, portal-api and portal-web launching the same service. Test tests/integration/test_portal_api.py first. Serve /healthz, /api/session, /api/bootstrap, /api/login, /api/logout, /auth/login and /auth/callback. Require a one-time bootstrap secret (auto-generate into a private state file when unset), hashed local passwords, expiring server sessions, CSRF checks, secure cookie settings and validated OIDC using discovery, PKCE, state, nonce and explicit identity allowlists. Provide admin and reader roles. Default to loopback and one server worker. No production data or external requests during tests.
- [ ] Persist under PORTAL_STATE_DIR default .portal with SQLite. Implement repository add, remove, selection, per-repo mining flag, provider setup with safe field allowlist and fixed environment or mounted file secret references. Keep credential values out of persistence, responses and errors. Only administrators may mutate. Restrict readers to configured repositories. Limit configurable model and storage endpoints to trusted operator settings so secrets cannot be redirected. Validate prerequisites by field. Supply /api/repos, /api/settings, /api/runs, /api/costs, per-repo rules inspection and exact hash approval.
- [ ] Add src/portal/jobs.py with persistent jobs for collect, backfill, mine, index, retry and initialization as applicable. Dispatch fixed command arguments, scoped repo, no shell, bounded runtime and sanitized outcome. Limit concurrent jobs and handle restarts. Make runner replaceable for Kubernetes. Reuse collector, miner and approval services. Surface costs as estimates only where available. Add portal docs, test offline auth, OIDC doubles, access checks, jobs and restart, update package entry tests. Hand off exact API contract.

### Task 2 — Web console
- [ ] Implement polished responsive static HTML, CSS and JS in src/portal/static served through the portal package. Design a high-contrast, accessible light operations console with original mark, restrained dark navigation, teal accents, repository list and clear run actions. Build first-run setup and login, overview, provider configuration, repository management, run details, rules with evidence and approval, cost visibility and help. Reuse actual API state throughout. Provide actionable validation, errors, empty, busy and disabled states. Use safe text insertion. No third-party assets or fictional dashboard data.
- [ ] Exercise first login, refresh, repository selection, jobs and logout with browser verification. Include regression tests for served assets, API wiring and safe rendering. Update operator documentation.

### Task 3 — Compose
- [ ] Add deploy/docker/Dockerfile, .dockerignore and docker-compose.yml. Build a non-root image from reviewed files with locked dependencies. Include UI and optional extras. Bind loopback, persist private state/data, provide service health checks, document bootstrap retrieval, optional PostgreSQL with pgvector and MCP profiles, and secret mounts. Keep host paths out of images. Verify copy .env.example to .env and docker compose up -d from a clean export with a unique ephemeral project. Confirm setup, persistence after restart and cleanup of only the test project.
