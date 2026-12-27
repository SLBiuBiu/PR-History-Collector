# Release validation for 0.1.0

The [v0.1.0 release](https://github.com/the-peretz/PR-History-Collector/releases/tag/v0.1.0) includes SHA256SUMS for the uploaded ZIP, wheel and source distribution. Download all four assets into one directory and run `shasum -a 256 -c SHA256SUMS`. GitHub also generates its own archives with different checksums. See the [distribution review](attribution.md#version-010-distribution-review) and the [CI results](https://github.com/the-peretz/PR-History-Collector/actions/workflows/ci.yml).

## Earlier candidate

These checks cover the 0.1.0 candidate at `8873c1c`. See the [attribution review](attribution.md) for scope. The [contributor guide](../../CONTRIBUTING.md) explains how to run checks.

## Tested locally

- Python 3.12 with all extras, Ruff and the full test suite with an empty disposable PostgreSQL 18 database and pgvector. The database test uses synthetic documents and embeddings. Starlette reported a deprecation warning for its HTTPX test client.
- Synthetic GitHub history, model responses, storage failures, worker recovery, indexing and scoped retrieval. The advisor reused a completed review when the PR and approved guidance stayed the same.
- Chromium on desktop and mobile layouts with a simulated worker. The Compose smoke test used temporary volumes and checked first login, session and repository persistence after restart, non-root execution, optional database and MCP health, and rejection of unauthenticated MCP requests.
- Helm lint and rendering for filesystem and AWS settings. Terraform formatting, initialization without a backend, validation and four mock plans. Actionlint checked workflow syntax.
- The dependency audit found no known advisories for all 81 locked runtime packages across platforms, including optional dependencies. This is a point-in-time result. Recheck the target platform and container separately.

## Platform parity checks

The [implementation plan](../superpowers/plans/2026-12-27-platform-parity.md)
covers updates through `759c5b8`. In the isolated checkout 852 tests passed.
The disposable pgvector case runs in [hosted CI](https://github.com/the-peretz/PR-History-Collector/actions/workflows/ci.yml).
The local checks also covered 11 Terraform mock plans, Helm rendering,
workflow linting, desktop and mobile Chromium navigation, and a simulated
collection. The Coolify Compose template ran locally with private volumes
and retained bootstrap state across a restart. This does not verify a live
proxy, DNS, certificate or provider connection.

## Release checklist

1. Repeat the checks on the release revision. Scan the full Git history and unpacked distributions for secrets, private identifiers, local settings and state. Inspect the source ZIP, wheel and source distribution. Install both Python artifacts in separate environments and check all eight commands and portal resources.
2. Resolve redistribution rights and notices, choose a private security reporting channel and obtain explicit publication authorization.
3. Verify hosted CI. Before production use, verify live integrations in an authorized test environment. GitHub App permissions, OIDC, real model endpoints, AWS billing and IAM, and cluster scheduling and persistence have not been exercised live. Keep paid features disabled until their access and costs have been reviewed.
