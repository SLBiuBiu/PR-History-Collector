# PR History Collector

Archive merged GitHub pull requests and turn recurring review feedback into rules your team approves.

[![Three PRs ask for a regression test. A maintainer collects the PRs, mines a rule, checks its evidence and approves it for the next review.](docs/images/demo.gif)](https://github.com/the-peretz/PR-History-Collector/raw/refs/heads/main/docs/images/demo.mp4)

[Download the 21-second demo in 1080p](https://github.com/the-peretz/PR-History-Collector/raw/refs/heads/main/docs/images/demo.mp4) · [View the portal](docs/images/dashboard.png)

The silent demo uses sample data and simulated jobs in the real portal. The final PR comment illustrates the optional review advisor.

- **Collect history** with a GitHub App and local disk. Save PRs, reviews, comments and diffs as JSON and Markdown. Resume interrupted runs or collect new merges.
- **Find related changes** with optional search. MCP can search up to 20 authorized repositories.
- **Reuse review feedback** with optional AI rule mining. Check the source PRs before approving a rule. The advisor can post a nonblocking checklist on new PRs. Opt-in expanded AI review covers up to 40 changed files within patch and request limits.

[Download v0.1.0 and checksums](https://github.com/the-peretz/PR-History-Collector/releases/tag/v0.1.0) · [Apache 2.0](LICENSE). See [validation results and limitations](docs/development/validation.md).

## Run the private portal

With Git and Docker Compose installed, clone the project and start the portal on loopback.
The first build downloads the image and dependencies. No credentials are needed to explore the console.

```sh
git clone https://github.com/the-peretz/PR-History-Collector.git
cd PR-History-Collector
umask 077
cp .env.example .env
docker compose up -d --wait
docker compose exec -T portal cat /state/private/bootstrap.secret
```

Read the one-time secret in a private terminal. Open [the console](http://127.0.0.1:8080/)
and use it to create the first administrator. The portal deletes the secret
after setup. Follow [First collection](docs/getting-started.md) to mount a
GitHub App key, add a repository and check the saved records, or use the
[standalone CLI](docs/getting-started.md#collect-locally).

When jobs finish, run `docker compose --profile '*' down` to stop services
and keep the volumes. Treat history, backups and search results as sensitive.
Redaction can miss secrets.

## Deploy and operate

For a private hosted portal, use the [Coolify template](deploy/docker/README.md#coolify)
or [Helm chart](deploy/helm/pr-history-collector/README.md). The optional
[AWS stack](deploy/terraform/aws/README.md) supports private portal DNS,
ACM validation and credential synchronization on existing infrastructure.
Operators supply the cluster, zones, internal load balancer, controllers and
secret values for these integrations.

The console includes an operator handbook, [Workspace sign-in](docs/development/portal-api.md#google-workspace-login),
run reports and cost estimates. Enable the [shared registry](docs/development/portal-api.md#sharing-active-repositories)
to let MCP and schedules follow active repositories. Review the
[migration guide](docs/migration.md) before importing legacy rules.

## Guides

| Goal | Read |
| --- | --- |
| Understand data flow and permissions | [Architecture](docs/architecture.md) · [Security](SECURITY.md) |
| Choose mining and embedding models | [LLM gateway and Amazon Bedrock](docs/providers.md#llm-gateway-and-bedrock) |
| Configure storage, models and search | [Providers and CLI](docs/providers.md) · [Settings](.env.example) |
| Use review guidance | [Rules](docs/providers.md#mine-and-approve-review-rules) · [Mining reports](docs/mining.md) · [MCP](docs/providers.md#read-only-mcp-server) · [Actions](docs/providers.md#optional-pr-review-advisor) |
| Operate the portal | [Compose](deploy/docker/README.md) · [Console and API](docs/development/portal-api.md) · [Deployment](docs/deployment.md) |
| Recover or upgrade | [Troubleshooting](docs/troubleshooting.md) · [Migration](docs/migration.md) · [Feature coverage](docs/feature-coverage.md) |
| Work on the project | [Contributing](CONTRIBUTING.md) · [Conduct](CODE_OF_CONDUCT.md) · [Changes](CHANGELOG.md) · [Roadmap](ROADMAP.md) |
