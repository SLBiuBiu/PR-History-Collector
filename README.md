# PR History Collector

Save merged GitHub pull requests, reviews, comments and diffs as JSON and Markdown.
Resume interrupted collections or update the archive as new PRs merge.
A GitHub App and local disk are enough to collect history.

Optional tools search similar changes, propose review rules backed by earlier PRs
and post a nonblocking checklist from rules you approve.

**[Local release candidate](docs/development/validation.md).** Publication is blocked pending
[redistribution review](docs/development/attribution.md) and owner authorization.

![Portal overview showing a selected repository, run controls and recent activity with synthetic data](docs/images/dashboard.png)

## Run the private portal

From a fresh checkout with Docker Compose, start the portal on loopback.
The first build downloads the image and dependencies. No credentials are
needed to explore the console.

```sh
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
| Configure storage, models and search | [Providers and CLI](docs/providers.md) · [Settings](.env.example) |
| Use review guidance | [Rules](docs/providers.md#mine-and-approve-review-rules) · [MCP](docs/providers.md#read-only-mcp-server) · [Actions](docs/providers.md#optional-pr-review-advisor) |
| Operate the portal | [Compose](deploy/docker/README.md) · [Console and API](docs/development/portal-api.md) · [Deployment](docs/deployment.md) |
| Recover or upgrade | [Troubleshooting](docs/troubleshooting.md) · [Migration](docs/migration.md) |
| Work on the project | [Contributing](CONTRIBUTING.md) · [Conduct](CODE_OF_CONDUCT.md) · [Changes](CHANGELOG.md) · [Roadmap](ROADMAP.md) |
