# Deployment

| Environment | Storage and execution | Operator guide |
| --- | --- | --- |
| Workstation | Local volumes, one portal with a subprocess worker, optional PostgreSQL and MCP | [Compose](../deploy/docker/README.md) |
| Existing Kubernetes cluster | Persistent portal state, shared POSIX history or S3, Jobs and optional CronJobs | [Helm](../deploy/helm/pr-history-collector/README.md) |
| Existing EKS cluster | Terraform provisions a bucket, roles and optional managed indexing. Helm consumes the output | [AWS setup and teardown](../deploy/terraform/aws/README.md) |

Start with a private network, one repository and a manual collection. For remote portal access configure [TLS and authentication](development/portal-api.md#first-login). Keep a single portal instance per SQLite store. Check worker access to the history store and confirm recovery from a backup before scheduling jobs. Configure MCP and schedules separately from the portal.

## Local validation

Run from the checkout root with Docker Compose and Helm installed. These checks validate configuration without installing a release. Use example values in a clean environment. Keep rendered output private.

```sh
docker compose --env-file .env.example --profile '*' config --quiet
helm lint deploy/helm/pr-history-collector
helm template demo deploy/helm/pr-history-collector > /dev/null
```

For Terraform run the [offline checks](../deploy/terraform/aws/README.md#offline-checks). Rendering and mock tests leave live permissions, storage behavior, model access and billing unverified. Review those in an authorized isolated environment before enabling paid jobs.
