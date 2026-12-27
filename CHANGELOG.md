# Changelog

## [0.1.1](https://github.com/the-peretz/PR-History-Collector/releases/tag/v0.1.1) — 2026-12-27

- Try rule mining on two synthetic datasets without GitHub, AWS or model credentials.
- Explore the public walkthrough and follow the new contributor links.
- Verify release downloads and multi-platform container images with GitHub attestations.
- Publish verified Python distributions using a separate PyPI Trusted Publisher workflow.

## [0.1.0](https://github.com/the-peretz/PR-History-Collector/releases/tag/v0.1.0) — 2026-12-27

- Collect merged GitHub PRs into local or S3 history with resumable checkpoints and optional managed ingestion.
- Search indexed history, mine and approve review guidance, and serve results through MCP and an optional Actions checklist.
- Manage repositories and jobs through a private portal with local or OIDC authentication.
- Run locally with Compose or deploy to Kubernetes with Helm and optional AWS infrastructure.

### Platform updates

- Track pending backfills and share active repository scope with scheduled workers and MCP. Shared mode is opt-in.
- Search across up to 20 authorized repositories and optionally expand review to 40 changed files.
- Import legacy rules for fresh approval, recognize legacy CI markers and monitor miner failures and spend.
- Configure Google Workspace access and browse the portal handbook.
- Deploy the portal on Coolify or configure private AWS DNS, ACM validation and secret synchronization.

Existing deployments should review [migration steps](docs/migration.md), particularly ingestion defaults and separate repository lists.
