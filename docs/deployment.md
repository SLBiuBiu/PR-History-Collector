# Deployment

| Environment | Storage and execution | Operator guide |
| --- | --- | --- |
| Workstation | Local volumes, one portal with a subprocess worker, optional PostgreSQL and MCP | [Compose](../deploy/docker/README.md) |
| Coolify | One private HTTPS portal, local jobs and two persistent volumes | [Coolify setup](../deploy/docker/README.md#coolify) |
| Existing Kubernetes cluster | Persistent portal state, shared POSIX history or S3, Jobs and optional CronJobs | [Helm](../deploy/helm/pr-history-collector/README.md) |
| Existing EKS cluster | Terraform provisions a bucket, roles and optional managed indexing, private portal DNS, ACM and secret containers. Helm consumes the output | [AWS setup and teardown](../deploy/terraform/aws/README.md) |

Start with a private network, one repository and a manual collection. For remote portal access configure [TLS and authentication](development/portal-api.md#first-login). Keep a single portal instance per SQLite store. Check worker access to the history store and confirm recovery from a backup before scheduling jobs. Configure MCP and schedules separately or enable the [shared registry](development/portal-api.md#sharing-active-repositories) for repository selection. Operators still supply schedules, identities, model access and credentials.

For [optional AWS integrations](../deploy/terraform/aws/README.md#private-portal-and-credential-synchronization), prepare the zones, internal ALB group and controllers first. Provision the infrastructure, fill credential containers outside Terraform, then install the chart and verify synchronization and routing. Remove dependent Helm resources before cloud teardown.

## Local validation

Run from the checkout root with Docker Compose and Helm installed. These checks validate configuration without installing a release. Use example values in a clean environment. Keep rendered output private.

```sh
docker compose --env-file .env.example --profile '*' config --quiet
PORTAL_DOMAIN=history.example.org docker compose -f deploy/docker/coolify.yml config --quiet
helm lint deploy/helm/pr-history-collector
helm template demo deploy/helm/pr-history-collector > /dev/null
```

For Terraform run the [offline checks](../deploy/terraform/aws/README.md#offline-checks). Rendering and mock tests leave live permissions, storage behavior, model access and billing unverified. Review those in an authorized isolated environment before enabling paid jobs.
