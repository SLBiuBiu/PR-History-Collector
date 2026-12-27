# Troubleshooting

| Symptom | First checks |
| --- | --- |
| Portal unavailable | Run `docker compose ps`. Wait for a healthy portal. Use `127.0.0.1` and the configured host port. Recreate the service after changing the environment. |
| Bootstrap secret missing | A successful setup removes the file. Use the existing login and confirm the Compose project and state volume. OIDC-only mode disables setup. Avoid deleting the volume. |
| Missing provider settings | Verify key presence in **Providers** and mounted file permissions for UID 10001. Saved fields override environment defaults. Presence checks cannot validate credentials. |
| Collection empty or denied | Verify App installation access to the selected repository, read permissions and the merge window. Check the portal selection separately from CLI `REPOS`. |
| Busy or interrupted job | Check **Runs** before starting again. A child may outlive the API. Leave lock files in place. See [local recovery](development/portal-api.md#local-worker-recovery) and [S3 leases](providers.md#output-and-recovery). |
| Ollama unreachable from Compose | Container loopback points to that container. Use a reachable trusted HTTPS endpoint with rates and budget configured, or run the CLI on the model host. |
| Search fails | Check the reader allowlist, model, dimensions and database access. Initialize and populate pgvector first. For managed ingestion use `pr-index --status` before considering a paid retry. |
| No checklist | Confirm the repository is allowed, the current candidate is approved and the runner can reach MCP. Check [event filters and fallback behavior](providers.md#optional-pr-review-advisor). |

Share only synthetic reproductions and scrubbed errors. Rendered Compose configuration, database URLs and request traces can reveal secrets. See [security reporting](../SECURITY.md).
