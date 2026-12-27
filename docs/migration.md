# Migrating an existing deployment

1. Pause schedules and wait for all writers and managed ingestion to finish. Record the old image, settings and storage locations. Back up portal state while stopped, history including checkpoints and approvals, and any database. Test restoration in isolation.
2. Select [storage and ingestion](providers.md#storage-and-ingestion) explicitly. A legacy bucket plus both KB IDs can enable paid ingestion automatically. For collection alone use a separate destination, set `INGESTION_PROVIDER=none` and remove both KB IDs. Set compatible-store endpoints via `S3_ENDPOINT_URL`.
3. Preserve relative [object keys](providers.md#output-and-recovery) and the matching checkpoints for the same source. Keep both managed spend and ingestion checkpoints together. Avoid reusing managed job state for a different data source. For a new source, plan a fresh collection and review indexing costs.
4. Configure portal repositories separately from CLI and MCP `REPOS`. Portal backfills leave the legacy S3 registry unchanged. Update CI fix producers to the [current prefix](providers.md#handling-repository-content). Review rules again if an old approval cannot be verified.
5. Test one repository before resuming schedules. Compare known PR numbers, Markdown, checkpoint progress and reader permissions. If the embedding model, endpoint or dimensions changed, initialize a fresh pgvector database and reindex. Removing source records also requires a rebuild to remove stale hits.

If checks fail, stop the new writers, reconcile any dispatched remote jobs and restore the matching old version, configuration and snapshots together. Restoring local files cannot cancel external work or reverse charges.
