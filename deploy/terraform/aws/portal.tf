variable "portal_endpoint" {
  type = object({
    host               = string
    private_zone_name  = string
    validation_zone_id = string
    alb_name           = string
    alb_group          = string
  })
  default = null
  validation {
    condition = var.portal_endpoint == null ? true : (
      can(regex("^[a-z0-9-]+([.][a-z0-9-]+)+$", var.portal_endpoint.host)) &&
      (var.portal_endpoint.host == var.portal_endpoint.private_zone_name || endswith(var.portal_endpoint.host, ".${var.portal_endpoint.private_zone_name}")) &&
      can(regex("^[a-z0-9][a-z0-9.-]{0,62}$", var.portal_endpoint.alb_group))
    )
    error_message = "Use a DNS hostname, distinct private and public zones and an existing ALB group."
  }
}

locals {
  endpoint_count = var.portal_endpoint == null ? 0 : 1
}

data "aws_lb" "portal" {
  count = local.endpoint_count
  name  = var.portal_endpoint.alb_name
  lifecycle {
    postcondition {
      condition     = self.internal && self.load_balancer_type == "application" && lookup(self.tags, "ingress.k8s.aws/stack", "") == var.portal_endpoint.alb_group
      error_message = "Select the internal Application Load Balancer managed by the specified IngressGroup."
    }
  }
}

data "aws_route53_zone" "portal" {
  count        = local.endpoint_count
  name         = var.portal_endpoint.private_zone_name
  private_zone = true
}

resource "aws_route53_record" "portal" {
  count   = local.endpoint_count
  zone_id = data.aws_route53_zone.portal[0].zone_id
  name    = var.portal_endpoint.host
  type    = "A"
  alias {
    name                   = data.aws_lb.portal[0].dns_name
    zone_id                = data.aws_lb.portal[0].zone_id
    evaluate_target_health = true
  }
}

resource "aws_acm_certificate" "portal" {
  count             = local.endpoint_count
  domain_name       = var.portal_endpoint.host
  validation_method = "DNS"
  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_route53_record" "validation" {
  count   = local.endpoint_count
  zone_id = var.portal_endpoint.validation_zone_id
  name    = one(aws_acm_certificate.portal[0].domain_validation_options).resource_record_name
  type    = "CNAME"
  records = [one(aws_acm_certificate.portal[0].domain_validation_options).resource_record_value]
  ttl     = 300
}

resource "aws_acm_certificate_validation" "portal" {
  count                   = local.endpoint_count
  certificate_arn         = aws_acm_certificate.portal[0].arn
  validation_record_fqdns = [aws_route53_record.validation[0].fqdn]
}

variable "credential_sync" {
  type = object({
    service_account = string
    worker          = optional(set(string), [])
    portal          = optional(set(string), [])
    mcp             = optional(set(string), [])
  })
  default = null
  validation {
    condition = var.credential_sync == null ? true : (
      can(regex("^[a-z0-9]([-a-z0-9]{0,61}[a-z0-9])?$", var.credential_sync.service_account)) &&
      !contains([for role in keys(local.access) : "${var.release}-${role}"], var.credential_sync.service_account) &&
      length(var.credential_sync.worker) + length(var.credential_sync.portal) + length(var.credential_sync.mcp) > 0 &&
      alltrue([for key in var.credential_sync.worker : contains(["GITHUB_PRIVATE_KEY_PEM", "OPENAI_API_KEY", "GATEWAY_API_KEY", "PGVECTOR_DSN"], key)]) &&
      alltrue([for key in var.credential_sync.portal : contains(["OIDC_CLIENT_SECRET", "PORTAL_BOOTSTRAP_SECRET"], key)]) &&
      alltrue([for key in var.credential_sync.mcp : contains(["MCP_BEARER_TOKEN", "OPENAI_API_KEY", "GATEWAY_API_KEY", "PGVECTOR_DSN"], key)]) &&
      (length(var.credential_sync.mcp) == 0 || contains(var.credential_sync.mcp, "MCP_BEARER_TOKEN"))
    )
    error_message = "Use a dedicated sync service account and supported credential names for each workload."
  }
}

locals {
  sync_count   = var.credential_sync == null ? 0 : 1
  credentials  = { for role in keys(local.access) : role => try(var.credential_sync[role], toset([])) }
  secret_names = flatten([for role, names in local.credentials : [for key in names : "${role}/${key}"]])
}

resource "aws_secretsmanager_secret" "credentials" {
  for_each                = toset(local.secret_names)
  name                    = "${var.release}/${each.key}"
  recovery_window_in_days = 30
}

resource "aws_iam_role" "sync" {
  count = local.sync_count
  name  = "${var.release}-sync"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Federated = data.aws_iam_openid_connect_provider.eks.arn }
      Action    = "sts:AssumeRoleWithWebIdentity"
      Condition = { StringEquals = {
        "${local.issuer}:sub" = "system:serviceaccount:${var.namespace}:${var.credential_sync.service_account}"
        "${local.issuer}:aud" = "sts.amazonaws.com"
      } }
    }]
  })
}

resource "aws_iam_role_policy" "sync" {
  count = local.sync_count
  role  = aws_iam_role.sync[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["secretsmanager:GetSecretValue", "secretsmanager:DescribeSecret"]
      Resource = [for secret in aws_secretsmanager_secret.credentials : secret.arn]
    }]
  })
}

locals {
  endpoint_values = { for cert in aws_acm_certificate_validation.portal : "portal" => {
    host           = var.portal_endpoint.host
    ingressClass   = "alb"
    albGroup       = var.portal_endpoint.alb_group
    certificateArn = cert.certificate_arn
  } }
  sync_values = { for role, keys in local.credentials : role => {
    store = var.credential_sync.service_account
    keys  = { for key in keys : key => aws_secretsmanager_secret.credentials["${role}/${key}"].name }
  } if length(keys) > 0 }
}
