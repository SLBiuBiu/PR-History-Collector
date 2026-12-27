# PR History Collector open-source migration

Approved direction for version 0.1.0 · 2026-12-27

## Release objective

A developer can collect GitHub pull request history on a laptop without a cloud account or paid AI service. A team can deploy the same application on Kubernetes with AWS services. Release all six components together under Apache-2.0. Keep GitHub as the first source control provider. Defer additional clouds, other forges and a public plugin SDK.

## Repository and publication boundaries

Work only in this independent monorepo. Keep the source repository read-only, including its Git metadata. Read selected files and review their contents before writing sanitized versions here. Never import Git history, remotes, private keys, credentials, deployment state, local overrides, caches, real PR data or internal runbooks. Replace organization identifiers, infrastructure values and fixtures with neutral configuration and synthetic examples. Review workflow triggers and permissions before enabling CI.

Keep the repository local until the owner explicitly authorizes publication. Before distributing code, verify redistribution rights and third-party obligations, preserve required attribution, include the Apache 2.0 license text and add NOTICE where applicable. Review author metadata and scan all history, including the initial commit, before publication.

## Layout and ownership

- src/core owns configuration validation, redacted record schemas, checkpoint semantics and provider contracts. Retain Python 3.12 support and existing CLI entry points.
- src/collector authenticates with a GitHub App, fetches PRs, reviews, comments and diffs, applies best-effort redaction and persists resumable records.
- src/knowledge_base renders documents and manages indexing and retrieval. src/rules_miner derives review guidance from saved history with spending controls.
- src/mcp_server exposes authenticated history lookup, search and rule retrieval. src/review_advisor and the GitHub Actions workflow deliver advisory feedback with minimal permissions.
- src/portal provides the web UI and REST API for authenticated setup, repository selection, jobs and status. Support local accounts and OIDC.
- src/providers contains storage, ai, vector, source_control, auth and jobs adapters. Application code calls typed interfaces. Keep SDK imports and provider credentials inside adapters or their configuration factories.
- deploy/docker, deploy/helm and deploy/terraform/aws own image packaging, Kubernetes workloads and AWS infrastructure respectively. Root docker-compose.yml and .env.example provide the local entry point.
- tests separates unit, integration and shared provider contract suites. Use docs for getting started, architecture, providers, deployment and development. Keep examples synthetic and scripts reproducible.

## Provider choices and configuration

| Capability | Local default or option | AWS deployment |
| --- | --- | --- |
| Records and checkpoints | Persistent filesystem or S3-compatible endpoint | S3 |
| Generation and embeddings | Optional OpenAI-compatible endpoint or Ollama | Bedrock generation and Titan embeddings |
| Retrieval | PostgreSQL with pgvector | Bedrock Knowledge Bases |
| Execution | Local worker with persistent job state | Kubernetes Jobs and scheduled runs |
| Login | Local account or OIDC | OIDC |
| Packaging | Docker Compose | Helm on EKS with Terraform |

Select adapters independently through validated settings. Require only credentials for enabled features. Default to filesystem storage and a local worker with AI disabled. Document compatible combinations, especially the S3 data source required by managed Bedrock ingestion. Reject incompatible configurations before network calls. The managed knowledge base handles its own embeddings. Local indexing uses the configured embedding endpoint and checks vector dimensions before writes.

After copying .env.example to .env, docker compose up -d starts a loopback-bound portal. Require a one-time bootstrap secret for first administrator setup, store password hashes and keep secrets out of responses and logs. The portal guides users through GitHub App credentials, repository selection and optional provider setup. Store secret references in persistent settings and resolve them from environment or mounted secrets. Show missing configuration by field name. Document which changes require restart. Target a five-minute local startup excluding downloads and external credential provisioning.

## Data flow and recovery

1. Validate configuration and acquire an exclusive run lock per repository. Backfill or resume from a durable cursor. Handle rate limits with bounded retries and report exhausted retries.
2. Redact before any persistent write, indexing or model request. Treat redaction as best effort and document residual risks. Preserve canonical JSON keys under prs/ partitioned by organization, repository, year and PR number. Keep compatible Markdown and metadata under kb/.
3. Write idempotently by PR identity. Advance the collection cursor only after records and required downstream work references are durable. A failed write leaves the batch replayable. Release locks on completion and recover expired leases after crashes.
4. Run optional indexing and mining independently. Persist failures for retry without recollecting GitHub history. Enforce configured spend limits across concurrent work, retain actual usage accounting and stop paid work when limits cannot be checked. Collection remains usable when AI is disabled or unavailable.
5. Serve direct record lookup independently of semantic search. Report disabled features explicitly. Check access to the requested repository before serving records, diffs or guidance. Treat PR content as untrusted input. Keep advisory output non-blocking and prevent duplicate feedback on retries.

## Migration sequence and acceptance

Use separate implementation plans for each milestone. The first plan covers the foundation and sanitized collector baseline only.

1. **Foundation and baseline.** Establish packaging, ignore rules, license, attribution review, synthetic fixtures and offline CI. Migrate the collector and its tests selectively. Verify record compatibility, redaction, pagination, resumability and spend guards against fake services. Keep this milestone runnable without live credentials.
2. **Portable collection.** Extract storage, source control and job interfaces. Implement filesystem, S3-compatible and AWS storage plus local workers. Verify clean local collection with no AWS or AI settings, restart after an interrupted write and concurrent lock contention.
3. **Knowledge and review.** Migrate indexing, mining, MCP and the advisory workflow. Add local and managed adapters. Verify retrieval, disabled AI, provider outages, permission boundaries, budget exhaustion and retry behavior with synthetic PRs.
4. **Portal and Compose.** Migrate web and API functionality. Test first login, OIDC, setup, repository access, job status and persistence across restarts. Exercise the complete local workflow from a clean checkout.
5. **Cloud deployment.** Generalize Terraform and Helm, implement Kubernetes execution and document permissions, cost controls and teardown. Terraform owns AWS resources and IAM. Helm owns workloads. Validate Terraform and render charts offline. Record live checks separately using an authorized isolated environment.
6. **Release validation.** Run lint, tests, packaging, dependency review, secret and identifier scans, and installation checks. Verify equivalent provider behavior for record keys, checkpoints, errors and retrieval. Document any unverified live integrations. Include README, CONTRIBUTING, SECURITY, CODE_OF_CONDUCT, CHANGELOG, ROADMAP, issue and pull request templates, provider examples and troubleshooting guidance. Require explicit publication approval.

A successful release demonstrates collection without AI, optional end-to-end local search and advisory output, and a documented AWS deployment path. Report mock and live test results separately.
