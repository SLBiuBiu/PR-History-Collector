# Release validation implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Deliver a tested local release candidate with explicit publication blockers.

**Architecture:** Validate a clean export and distribution artifacts independently of source checkout. Keep all checks and release files local.

**Tech Stack:** Python 3.12, uv, pytest, Docker Compose, Helm and Terraform.

---

Work in the independent repository only. Review inputs in memory before migration. Use synthetic data, test each behavior before implementation and run focused tests with `uv run --frozen --all-extras pytest -q` and selected paths. Run Ruff, scan changed files, review and commit locally after each task. Run checks sequentially with bounded timeouts.

### Task 1 — Community files and release checks
- [ ] Provide README navigation, getting started, architecture, providers, deployment and troubleshooting docs, CONTRIBUTING, SECURITY, CODE_OF_CONDUCT, CHANGELOG, ROADMAP, issue and PR templates. Document limitations and migrations. Update attribution review, contribution rights and notices. Add repeatable CI checks for lint, tests, dependency review, secrets, workflows, infrastructure and packaging. No publishing or live provider calls.
- [ ] Run full tests, clean installation, wheel and source distribution inspection, CLI imports, actionlint, Helm lint, Terraform checks, dependency advisory and license review, Gitleaks and identifier scans. Exercise simulated local operation and a temporary pgvector instance. Record verified and outstanding work separately. Confirm clean local main and no remotes. Do not publish until redistribution clearance and owner authorization.
