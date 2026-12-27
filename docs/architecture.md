# Architecture

The CLI, local portal worker and Kubernetes Jobs use the same collection commands. The portal stores users, settings, repository selections and job status in SQLite. It keeps history in a separate store. The CLI has its own environment and can run without the portal.

```mermaid
flowchart LR
    GitHub --> Collector --> History["Filesystem or S3"]
    History --> Miner --> Candidate --> Approval["Human approval"]
    History --> Index["pgvector or Bedrock Knowledge Bases"]
    History --> MCP
    Index --> MCP
    Approval --> MCP
    MCP --> Advisor["Actions checklist"]
```

## What survives a restart

- [Collection](../src/collector) reads through a GitHub App, applies pattern-based redaction and writes per-PR JSON, Markdown and metadata. A checkpoint tracks progress. Retrying can replace the same records. Updates across files can be interrupted. Large patches and nested review threads may be incomplete.
- [Indexing](../src/knowledge_base) uses saved documents. PostgreSQL tracks a model configuration. Managed ingestion syncs a whole S3 data source. See [recovery semantics](providers.md#index-and-search-pr-history).
- [Mining](../src/rules_miner) proposes rules with PR evidence. A human reviews the candidate and approves its hash. Protect the evidence, rules and approval records together. A new candidate needs new approval.
- [Portal](../src/portal) run status can diverge from worker progress after a crash. Inspect [worker recovery](development/portal-api.md#local-worker-recovery) before resubmission.

## Who can read the data

Portal readers share access to configured repositories. Administrators can also change settings, run jobs and approve guidance. [MCP](../src/mcp_server) has a separate bearer token and repository list. Every holder can read all listed repositories. Removing a portal repository leaves its data and MCP configuration intact.

The [advisor](../src/review_advisor) posts approved guidance where PR readers can see it. Optional model review sends patch content beyond GitHub. Review [data flows and limits](providers.md#optional-ai-review-of-changed-lines) before enabling it. Use separate deployments for groups with different access rights.
