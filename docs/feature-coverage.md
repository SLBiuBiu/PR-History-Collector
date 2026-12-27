# Feature coverage and migration differences

Use this map when moving an existing installation. The [migration guide](migration.md) covers backups and recovery. API paths, provider configuration and deployment resources have changed.

| Workflow | Where to find it |
| --- | --- |
| Incremental collection, full history, checkpoints, retries, redaction, PR JSON and Markdown | [First collection](getting-started.md) and [storage](providers.md) |
| Managed ingestion, estimated spend stops and indexing | [Provider guide](providers.md) and [AWS deployment](../deploy/terraform/aws/README.md) |
| Rule extraction, clustering, consolidation, evaluation, approval and retry | [Review rules](providers.md#mine-and-approve-review-rules) and [mining reports](mining.md) |
| Search, similar PRs, individual records, approved rules and repository listing | [MCP](providers.md#read-only-mcp-server) |
| PR feedback, private runner selection, optional historical links and AI review | [Advisor](providers.md#optional-pr-review-advisor) |
| Repository verification, backfill, mining selection, counts, run details, reporting, approvals and audit | [Portal API](development/portal-api.md) |
| Scheduled collection and mining, one-off Jobs, private ingress, secret synchronization and admission controls | [Helm](../deploy/helm/pr-history-collector/README.md) |
| Bucket version retention, workload roles, vector storage, alarms, billing and inference attribution | [Terraform](../deploy/terraform/aws/README.md) |

## Differences to plan for

- The web UI and API run together. Local login and OIDC replace a separate web service and its private authentication bridge. The two portal commands start the same application. Keep one active portal per state directory.
- The portal stores its registry and audit in SQLite. Configure MCP scope and scheduled tasks explicitly. Editing a portal repository does not rewrite Kubernetes schedules, MCP permissions or a legacy S3 registry. GitHub verification and immediate backfill are optional when adding a repository.
- MCP clients specify an allowed owner/repository for search. The advisor posts approved guidance and can call a configured model. It does not run a coding agent on the checkout. It limits changed-line review and requires explicit opt-ins. Mining stops publication after an extraction failure.
- The deployment expects operator-managed cluster access, DNS, TLS, secret stores, admission prerequisites and model permissions. Private runner configuration, identity-provider settings and cloud account resources do not carry over. Historical run reports read stored objects and can take time on large archives.
- [Local validation](development/validation.md) and the repository's Actions results cover synthetic data and mock cloud plans. Validate real access, network routes, charges and recovery on an isolated deployment before production use.
