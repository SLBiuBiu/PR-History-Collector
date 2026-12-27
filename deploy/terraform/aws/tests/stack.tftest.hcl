mock_provider "aws" {
  override_during = plan
  mock_data "aws_caller_identity" {
    defaults = { account_id = "123456789012" }
  }
  mock_data "aws_iam_openid_connect_provider" {
    defaults = { arn = "arn:aws:iam::123456789012:oidc-provider/issuer.example.invalid/id/demo" }
  }
  mock_resource "aws_sns_topic" {
    defaults = { arn = "arn:aws:sns:us-east-1:123456789012:example-archive-test-operations" }
  }
  mock_resource "aws_s3_bucket" {
    defaults = { arn = "arn:aws:s3:::example-archive-test" }
  }
  mock_resource "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::123456789012:role/example" }
  }
  mock_resource "aws_s3vectors_index" {
    defaults = { index_arn = "arn:aws:s3vectors:us-east-1:123456789012:bucket/example/index/history" }
  }
  mock_resource "aws_bedrockagent_data_source" {
    defaults = { data_source_id = "SOURCE1234" }
  }
  mock_resource "aws_bedrockagent_knowledge_base" {
    defaults = { id = "TEST123456", arn = "arn:aws:bedrock:us-east-1:123456789012:knowledge-base/TEST123456" }
  }
}

mock_provider "time" {}

variables {
  region      = "us-east-1"
  bucket_name = "example-archive-test"
  namespace   = "demo"
  release     = "archive"
  oidc_issuer = "https://issuer.example.invalid/id/demo"
}

run "private_storage" {
  command = plan
  assert {
    condition = (
      aws_s3_bucket_public_access_block.history.restrict_public_buckets &&
      one(aws_s3_bucket_versioning.history.versioning_configuration).status == "Enabled" &&
      one(one(aws_s3_bucket_server_side_encryption_configuration.history.rule).apply_server_side_encryption_by_default).sse_algorithm == "AES256" &&
      jsondecode(aws_s3_bucket_policy.history.policy).Statement[0].Condition.Bool["aws:SecureTransport"] == "false"
    )
    error_message = "Require private versioned encrypted storage and TLS."
  }
  assert {
    condition = (
      length(aws_bedrockagent_knowledge_base.history) == 0 &&
      length(aws_budgets_budget.monthly) == 0 &&
      yamldecode(output.helm_values).storage.bucket == var.bucket_name
    )
    error_message = "Storage alone must work without optional services."
  }
  assert {
    condition = (
      alltrue([for key, role in aws_iam_role.workload :
        jsondecode(role.assume_role_policy).Statement[0].Condition.StringEquals["issuer.example.invalid/id/demo:sub"] == "system:serviceaccount:demo:archive-${key}" &&
        jsondecode(role.assume_role_policy).Statement[0].Condition.StringEquals["issuer.example.invalid/id/demo:aud"] == "sts.amazonaws.com"
      ]) &&
      length(aws_iam_role.workload) == 3
    )
    error_message = "Bind each service account individually."
  }
  assert {
    condition = (
      !can(regex("PutObject|DeleteObject|bedrock:", aws_iam_role_policy.workload["mcp"].policy)) &&
      !strcontains(aws_iam_role_policy.workload["worker"].policy, "approval.sha256") &&
      !strcontains(aws_iam_role_policy.workload["portal"].policy, "prs/")
    )
    error_message = "Keep retrieval, collection and approval separate."
  }
}

run "managed" {
  command = plan
  variables {
    enable_bedrock      = true
    embedding_limit_usd = 5
    budget              = { usd = 20, email = "test@example.invalid" }
  }
  assert {
    condition = (
      one(one(one(aws_bedrockagent_data_source.history[0].data_source_configuration).s3_configuration).inclusion_prefixes) == "kb/" &&
      aws_s3vectors_index.history[0].dimension == 1024
    )
    error_message = "Ingest only KB documents."
  }
  assert {
    condition = yamldecode(output.helm_values).env == {
      KB_ID              = "TEST123456"
      KB_DATA_SOURCE_ID  = "SOURCE1234"
      INGESTION_PROVIDER = "bedrock"
      VECTOR_PROVIDER    = "bedrock"
      SPEND_LIMIT_USD    = "5"
    }
    error_message = "Ingest only KB documents and configure Helm."
  }
  assert {
    condition = (
      strcontains(aws_iam_role_policy.workload["worker"].policy, "bedrock:StartIngestionJob") &&
      strcontains(aws_iam_role_policy.workload["mcp"].policy, "bedrock:Retrieve") &&
      !strcontains(aws_iam_role_policy.workload["portal"].policy, "bedrock:") &&
      length(aws_budgets_budget.monthly[0].cost_filter) == 0 &&
      toset([for n in aws_budgets_budget.monthly[0].notification : "${n.notification_type}-${n.threshold}"]) == toset(["ACTUAL-80", "ACTUAL-100", "FORECASTED-100"])
    )
    error_message = "Scope managed operations and send budget notifications."
  }
}

run "reject_wildcard" {
  command = plan
  variables {
    namespace = "*"
  }
  expect_failures = [var.namespace]
}


run "reject_missing_limit" {
  command = plan
  variables {
    enable_bedrock = true
  }
  expect_failures = [var.embedding_limit_usd]
}

run "operations" {
  command = plan
  variables {
    enable_bedrock      = true
    embedding_limit_usd = 5
    operations_email    = "operator@example.invalid"
    daily_heartbeat     = true
  }
  assert {
    condition = (
      length(aws_cloudwatch_metric_alarm.operations) == 5 &&
      aws_cloudwatch_metric_alarm.operations["PRsCollected"].statistic == "SampleCount" &&
      aws_cloudwatch_metric_alarm.operations["PRsCollected"].treat_missing_data == "breaching" &&
      aws_cloudwatch_metric_alarm.operations["MinerSpendHalt"].treat_missing_data == "notBreaching" &&
      yamldecode(output.helm_values).env.MINER_METRICS == "true"
    )
    error_message = "Notify on failed work, spend stops and missing daily reports."
  }
}

run "optional_services" {
  command = plan
  variables {
    account_costs            = true
    noncurrent_days          = 30
    miner_profile_source_arn = "arn:aws:bedrock:us-east-1::foundation-model/example"
  }
  assert {
    condition = (
      length(aws_s3_bucket_lifecycle_configuration.history) == 1 &&
      strcontains(aws_iam_role_policy.billing[0].policy, "ce:GetCostAndUsage") &&
      aws_bedrock_inference_profile.miner[0].name == "archive-miner"
    )
    error_message = "Requested operational integrations must be provisioned."
  }
}

run "bedrock_budget" {
  command = plan
  variables {
    budget = { usd = 20, email = "test@example.invalid", bedrock_only = true }
  }
  assert {
    condition = (
      one(aws_budgets_budget.monthly[0].cost_filter).name == "Service" &&
      one(one(aws_budgets_budget.monthly[0].cost_filter).values) == "Amazon Bedrock"
    )
    error_message = "Scope the optional budget to the Bedrock service."
  }
}
