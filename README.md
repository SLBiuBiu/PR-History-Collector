# PR History Collector

Save merged GitHub pull requests, reviews, comments and diffs as JSON and Markdown.
Resume interrupted collections or update the archive as new PRs merge.
A GitHub App and local disk are enough to collect history.

Optional tools search similar changes, propose review rules backed by earlier PRs
and post a nonblocking checklist from rules you approve.

Licensed under [Apache 2.0](LICENSE). See [validation results and limitations](docs/development/validation.md).

![Portal overview showing a selected repository, run controls and recent activity with synthetic data](docs/images/dashboard.png)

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
