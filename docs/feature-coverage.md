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
| Bucket retention, roles, vectors, alarms, billing, inference attribution, private portal DNS, ACM and Secrets Manager | [Terraform](../deploy/terraform/aws/README.md) |
| Workspace sign-in, in-console handbook and shared repository scope | [Portal operations](development/portal-api.md) |
| Legacy CI markers and rule import with fresh approval | [Migration](migration.md#legacy-ci-comments-and-rules) |
| Docker Compose and private Coolify portal | [Container guide](../deploy/docker/README.md) |

## Differences to plan for

- Keep one portal process per SQLite store. The web UI and API run together. Both portal commands launch the same application. Local login and OIDC are available. Google Workspace mode grants every matching verified domain member reader access and uses explicit admin emails.
- New repositories requesting a backfill stay pending until that backfill succeeds. The optional shared registry publishes active entries to `_config/active.json` for MCP and scheduled workers. Explicit scopes narrow access and mining also requires the mining flag. Failed publication can leave stale access. Pause consumers for urgent revocations. Removal preserves archives and running jobs. CLI configuration and the legacy S3 registry remain separate.
- MCP search can query up to 20 authorized repositories when the repository is omitted. Each incurs a vector query. Larger scopes require a single repository. Every token holder shares the server's scope.
- The advisor never runs PR code. Default guidance uses approved rules. Opt-in AI review considers ten files or up to 40 with [expanded review](providers.md#expanded-ai-review). Missing patches, size limits and failed batches can leave gaps. Review raw patch and commit data sharing before enabling it.
- Extraction or consolidation failures block publication. Mining records include usage and estimates when available. Optional CloudWatch metrics and stored reports can miss events. Reports scan stored objects. Estimates and budget alerts cannot cap actual charges. Legacy imports require matching evidence records and fresh approval.
- [Coolify](../deploy/docker/README.md#coolify) uses operator-managed HTTPS and local volumes. The [AWS options](../deploy/terraform/aws/README.md#private-portal-and-credential-synchronization) need existing zones, an internal ALB group, EKS identities and controllers as applicable. Operators supply secrets, model permissions, identity-provider settings, runners and admission prerequisites. MCP routing is separate.
- [Local validation](development/validation.md), Compose checks, chart rendering and mocked plans leave live integrations unverified. Test access, network routes, costs and recovery in isolation before production.
