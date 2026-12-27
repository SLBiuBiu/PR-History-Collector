terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.27"
    }
    time = {
      source  = "hashicorp/time"
      version = "~> 0.14"
    }
  }
}

provider "aws" {
  region = var.region
}

variable "region" {
  type = string
  validation {
    condition     = can(regex("^[a-z]{2}-[a-z]+-[0-9]+$", var.region))
    error_message = "Use a commercial AWS region."
  }
}

variable "bucket_name" {
  type = string
  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$", var.bucket_name))
    error_message = "Supply a unique lowercase S3 bucket name without dots."
  }
}

variable "release" {
  type = string
  validation {
    condition     = can(regex("^[a-z0-9]([-a-z0-9]{0,51}[a-z0-9])?$", var.release))
    error_message = "Use a Helm release DNS label up to 53 characters."
  }
}

variable "namespace" {
  type = string
  validation {
    condition     = can(regex("^[a-z0-9]([-a-z0-9]{0,61}[a-z0-9])?$", var.namespace))
    error_message = "Use the Kubernetes namespace DNS label."
  }
}

variable "oidc_issuer" {
  type        = string
  description = "Exact HTTPS issuer URL from the existing EKS cluster."
  validation {
    condition     = can(regex("^https://[a-z0-9.-]+/id/[a-zA-Z0-9]+$", var.oidc_issuer))
    error_message = "Supply the cluster issuer URL ending in /id/<identifier>."
  }
}

variable "enable_bedrock" {
  type    = bool
  default = false
}

variable "budget" {
  type    = object({ usd = number, email = string, bedrock_only = optional(bool, false) })
  default = null
  validation {
    condition     = var.budget == null ? true : var.budget.usd > 0 && can(regex("^[^ @]+@[^ @]+[.][^ @]+$", var.budget.email))
    error_message = "Set a positive monthly budget in USD and a notification address."
  }
}

resource "aws_budgets_budget" "monthly" {
  count        = var.budget == null ? 0 : 1
  name         = "${var.bucket_name}-monthly"
  budget_type  = "COST"
  time_unit    = "MONTHLY"
  limit_unit   = "USD"
  limit_amount = tostring(var.budget.usd)

  dynamic "cost_filter" {
    for_each = var.budget.bedrock_only ? [1] : []
    content {
      name   = "Service"
      values = ["Amazon Bedrock"]
    }
  }

  dynamic "notification" {
    for_each = [
      { type = "ACTUAL", threshold = 80 },
      { type = "ACTUAL", threshold = 100 },
      { type = "FORECASTED", threshold = 100 },
    ]
    content {
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value.threshold
      threshold_type             = "PERCENTAGE"
      notification_type          = notification.value.type
      subscriber_email_addresses = [var.budget.email]
    }
  }
}

variable "embedding_limit_usd" {
  type        = number
  default     = null
  description = "Collector estimate limit for the pending managed ingestion backlog."
  validation {
    condition     = !var.enable_bedrock || try(var.embedding_limit_usd > 0, false)
    error_message = "Choose a positive embedding_limit_usd before enabling managed ingestion."
  }
}
