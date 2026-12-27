variable "operations_email" {
  type        = string
  default     = null
  description = "Optional destination for managed collector and miner CloudWatch alarms."
  validation {
    condition     = var.operations_email == null || (var.enable_bedrock && can(regex("^[^ @]+@[^ @]+[.][^ @]+$", var.operations_email)))
    error_message = "Operational alerts require a valid email and managed ingestion."
  }
}

variable "daily_heartbeat" {
  type    = bool
  default = false
  validation {
    condition     = !var.daily_heartbeat || var.operations_email != null
    error_message = "Set operations_email for the daily collector heartbeat."
  }
}

locals {
  alarms = var.operations_email == null ? toset([]) : setunion(
    toset(["RunFailed", "ReposFailed", "SpendHalt", "MinerSpendHalt"]),
    var.daily_heartbeat ? toset(["PRsCollected"]) : toset([])
  )
}

resource "aws_sns_topic" "operations" {
  count = var.operations_email == null ? 0 : 1
  name  = "${var.bucket_name}-operations"
}

resource "aws_sns_topic_subscription" "operations" {
  count     = length(aws_sns_topic.operations)
  topic_arn = aws_sns_topic.operations[0].arn
  protocol  = "email"
  endpoint  = var.operations_email
}

resource "aws_sns_topic_policy" "operations" {
  count = length(aws_sns_topic.operations)
  arn   = aws_sns_topic.operations[0].arn
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "cloudwatch.amazonaws.com" }
      Action    = "sns:Publish"
      Resource  = aws_sns_topic.operations[0].arn
      Condition = {
        ArnLike = { "aws:SourceArn" = "arn:aws:cloudwatch:${var.region}:${data.aws_caller_identity.current[0].account_id}:alarm:${var.bucket_name}-*" }
      }
    }]
  })
}

resource "aws_cloudwatch_metric_alarm" "operations" {
  for_each            = local.alarms
  alarm_name          = "${var.bucket_name}-${each.key}"
  namespace           = "PRCollector"
  metric_name         = each.key
  statistic           = each.key == "PRsCollected" ? "SampleCount" : "Maximum"
  comparison_operator = each.key == "PRsCollected" ? "LessThanThreshold" : "GreaterThanOrEqualToThreshold"
  period              = each.key == "PRsCollected" ? 3600 : 300
  evaluation_periods  = each.key == "PRsCollected" ? 26 : 1
  threshold           = 1
  treat_missing_data  = each.key == "PRsCollected" ? "breaching" : "notBreaching"
  alarm_actions       = [aws_sns_topic.operations[0].arn]
  ok_actions          = [aws_sns_topic.operations[0].arn]
}

variable "account_costs" {
  type        = bool
  default     = false
  description = "Grant the portal account-wide Cost Explorer read access."
}

resource "aws_iam_role_policy" "billing" {
  count = var.account_costs ? 1 : 0
  role  = aws_iam_role.workload["portal"].id
  policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = "ce:GetCostAndUsage", Resource = "*" }]
  })
}
