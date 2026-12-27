data "aws_caller_identity" "current" {
  count = local.managed_count
}

locals {
  managed_count = var.enable_bedrock ? 1 : 0
  model         = "arn:aws:bedrock:${var.region}::foundation-model/amazon.titan-embed-text-v2:0"
  dimensions    = 1024
}

resource "aws_s3vectors_vector_bucket" "history" {
  count              = local.managed_count
  vector_bucket_name = var.bucket_name
  force_destroy      = false
}

resource "aws_s3vectors_index" "history" {
  count              = local.managed_count
  vector_bucket_name = aws_s3vectors_vector_bucket.history[0].vector_bucket_name
  index_name         = "history"
  dimension          = local.dimensions
  data_type          = "float32"
  distance_metric    = "cosine"
  metadata_configuration {
    non_filterable_metadata_keys = ["AMAZON_BEDROCK_TEXT", "AMAZON_BEDROCK_METADATA"]
  }
}

resource "aws_iam_role" "ingestion" {
  count = local.managed_count
  name  = "${var.release}-ingestion"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "bedrock.amazonaws.com" }
      Condition = {
        StringEquals = { "aws:SourceAccount" = data.aws_caller_identity.current[0].account_id }
        ArnLike      = { "aws:SourceArn" = "arn:aws:bedrock:${var.region}:${data.aws_caller_identity.current[0].account_id}:knowledge-base/*" }
      }
    }]
  })
}

resource "aws_iam_role_policy" "ingestion" {
  count = local.managed_count
  role  = aws_iam_role.ingestion[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = "s3:ListBucket", Resource = aws_s3_bucket.history.arn },
      { Effect = "Allow", Action = "s3:GetObject", Resource = "${aws_s3_bucket.history.arn}/kb/*" },
      { Effect = "Allow", Action = "bedrock:InvokeModel", Resource = local.model },
      {
        Effect   = "Allow"
        Action   = ["s3vectors:GetIndex", "s3vectors:GetVectors", "s3vectors:PutVectors", "s3vectors:DeleteVectors", "s3vectors:QueryVectors"]
        Resource = aws_s3vectors_index.history[0].index_arn
      }
    ]
  })
}

# Allow IAM changes to propagate before Bedrock checks its execution role.
resource "time_sleep" "propagation" {
  count           = local.managed_count
  create_duration = "30s"
  triggers        = { policy = aws_iam_role_policy.ingestion[0].policy }
}

resource "aws_bedrockagent_knowledge_base" "history" {
  count      = local.managed_count
  name       = var.release
  role_arn   = aws_iam_role.ingestion[0].arn
  depends_on = [time_sleep.propagation]

  knowledge_base_configuration {
    type = "VECTOR"
    vector_knowledge_base_configuration {
      embedding_model_arn = local.model
      embedding_model_configuration {
        bedrock_embedding_model_configuration {
          dimensions          = local.dimensions
          embedding_data_type = "FLOAT32"
        }
      }
    }
  }

  storage_configuration {
    type = "S3_VECTORS"
    s3_vectors_configuration {
      index_arn = aws_s3vectors_index.history[0].index_arn
    }
  }
}

resource "aws_bedrockagent_data_source" "history" {
  count                = local.managed_count
  knowledge_base_id    = aws_bedrockagent_knowledge_base.history[0].id
  name                 = "history-documents"
  data_deletion_policy = "DELETE"

  data_source_configuration {
    type = "S3"
    s3_configuration {
      bucket_arn         = aws_s3_bucket.history.arn
      inclusion_prefixes = ["kb/"]
    }
  }
}

variable "miner_profile_source_arn" {
  type        = string
  default     = null
  description = "Optional Bedrock model or system inference profile ARN for miner cost attribution."
  validation {
    condition     = var.miner_profile_source_arn == null || can(regex("^arn:aws:bedrock:[a-z0-9-]+:[0-9]{0,12}:(foundation-model|inference-profile)/[A-Za-z0-9._:-]+$", var.miner_profile_source_arn))
    error_message = "Use an explicit Bedrock model or system inference profile ARN."
  }
}

resource "aws_bedrock_inference_profile" "miner" {
  count = var.miner_profile_source_arn == null ? 0 : 1
  name  = "${var.release}-miner"
  model_source {
    copy_from = var.miner_profile_source_arn
  }
  tags = { Application = var.release, Component = "miner" }
}

output "miner_profile_arn" {
  value = one(aws_bedrock_inference_profile.miner[*].inference_profile_arn)
}
