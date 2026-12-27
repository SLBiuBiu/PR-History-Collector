# Cloud deployment implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Provide a portable chart and AWS provisioning for an existing cluster.

**Architecture:** Terraform provisions AWS resources and identity. Helm owns workloads. Deployment requires operator-provided secrets, image and trust settings.

**Tech Stack:** Python 3.12, uv, pytest, Docker Compose, Helm and Terraform.

---

Work in the independent repository only. Review inputs in memory before migration. Use synthetic data, test each behavior before implementation and run focused tests with `uv run --frozen --all-extras pytest -q` and selected paths. Run Ruff, scan changed files, review and commit locally after each task. Run checks sequentially with bounded timeouts.

### Task 1 — Kubernetes and Helm
- [ ] Implement Kubernetes execution for the portal through the same job interface with fixed commands, scoped inputs, least-privilege service accounts, status, timeout and restart reconciliation. Test with fake API responses.
- [ ] Add deploy/helm/pr-history-collector with portal, optional MCP and configurable CronJobs, namespace-scoped RBAC, persistent state, non-root security contexts, existing Secret references and service account annotations. Ensure portal-launched jobs receive required settings and no portal secrets. Validate helm lint and rendered local and AWS variants. Document installation, permissions and cleanup.

### Task 2 — Terraform AWS
- [ ] Generalize the reviewed AWS resource definitions in deploy/terraform/aws for a new private encrypted S3 bucket, identity for existing EKS via IRSA, least privilege roles for Helm service accounts and optional Bedrock Knowledge Base, data source, vector infrastructure and budget controls. Do not migrate deployment overrides or state. Supply generic inputs, examples, outputs for Helm and operator setup instructions, billing cautions, teardown and retention. Add offline checks. Run terraform fmt -check, init -backend=false, validate and mocked tests without AWS credentials. Never apply.
