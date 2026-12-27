# Signed distribution Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Ship verified versioned GitHub releases, GHCR images and PyPI packages.

**Architecture:** A main-only manual dispatch takes the version from pyproject after successful CI on the same SHA. Use separate permissions per job, pinned actions, GitHub keyless provenance for release assets and the OCI digest, and a separate OIDC workflow for PyPI.

**Tech Stack:** Actions, Docker Buildx, Python 3.12, uv, gh, Sigstore

---

[Shared scope](../specs/2026-12-27-installation-adoption.md). Use an isolated branch and run bounded foreground commands sequentially. Review the implementation against requirements and then review code quality before moving on.

### Task 1 — Release automation

- [x] Create tests/unit/test_distribution.py first. Run `uv run --frozen --all-extras pytest -q tests/unit/test_distribution.py` and confirm missing workflows. Assert pinned actions, job permissions, a tested main commit, asset and image attestations and a gated PyPI job.
- [x] Create .github/workflows/release.yml. Reject refs except refs/heads/main and verify the same commit passed ci.yml. Parse `tomllib.load(open("pyproject.toml", "rb"))["project"]["version"]` and require three numeric components. Build with `uv build --python 3.12`, add `git archive --format=zip --prefix=PR-History-Collector-$version/ HEAD` and run `sha256sum *.whl *.tar.gz *.zip > SHA256SUMS` in dist. Sign all four via actions/attest. Publish a GitHub release using `gh release create "v$version" --target "$GITHUB_SHA"` and all four assets. Support safe partial retries without overwriting releases.
- [x] Build deploy/docker/Dockerfile for linux/amd64 and linux/arm64 with OCI source, revision and license labels. Push version and latest to ghcr.io/the-peretz/pr-history-collector. Sign the index digest via actions/attest. Ensure the final image carries LICENSE and installed notices.
- [x] Create .github/workflows/pypi.yml. Use workflow_dispatch from main and an opt-in automatic path for future releases. Download only the matching GitHub release wheel and sdist, verify both with `gh attestation verify --repo "$GITHUB_REPOSITORY" --signer-workflow "$GITHUB_REPOSITORY/.github/workflows/release.yml"` and bind the source SHA. Use environment pypi, OIDC, and pypa/gh-action-pypi-publish with attestations. Document setup, retry and verification in docs/distribution.md.
- [x] Run actionlint and the focused tests again. Expect zero errors. Commit with `git commit -m 'Automate tested releases and signed registry distribution'`.
- [x] After adoption changes, update pyproject.toml, uv.lock, tests/unit/test_package.py, CHANGELOG.md, README.md and CONTRIBUTING.md for 0.1.1. Run `uv lock --offline`, `uv run --frozen --all-extras pytest -q`, `actionlint`, `gitleaks git --redact`, and check hosted CI. Push only reviewed main.
- [x] Run `gh workflow run release.yml --ref main`. Verify public downloads against SHA256SUMS, signed provenance and image manifests. Dispatch pypi.yml once the pending publisher exists, check https://pypi.org/pypi/pr-collector/0.1.1/json against both hashes and enable automatic PyPI releases after successful setup. Record account-only blockers without publishing to another namespace.

[Release v0.1.1](https://github.com/the-peretz/PR-History-Collector/releases/tag/v0.1.1) passed [CI](https://github.com/the-peretz/PR-History-Collector/actions/runs/52176327200). Verified all four signed release files and the image index against commit `1d27266`. Both PyPI file hashes matched the release. An anonymous image pull and a clean Python installation each exposed all eight command entry points. Automatic PyPI publication is enabled for future successful signed releases.
