# Document Intelligence on AWS, built to cost almost nothing when nobody uses it.
#
#   browser --upload--> S3 --event--> SQS --> worker Lambda --> Aurora (vectors, text, fields)
#   browser --ask----> Function URL --> web Lambda -----------> Aurora + Bedrock
#
# There is no server, no load balancer, no NAT gateway and no VPC. Those four are what usually eats the credits.

terraform {
  required_version = ">= 1.9"
  required_providers {
    aws    = { source = "hashicorp/aws", version = "~> 6.75" }
    random = { source = "hashicorp/random", version = "~> 3.6" }
  }
}

provider "aws" {
  region = var.region
  default_tags { tags = { project = var.name } }
}

data "aws_caller_identity" "me" {}
data "aws_rds_cluster" "db" { cluster_identifier = var.name } # created by infra/database.sh, see the note there

locals {
  account = data.aws_caller_identity.me.account_id
  db_url  = "postgresql://docintel_app@${data.aws_rds_cluster.db.endpoint}:5432/postgres?sslmode=require"
  settings = {
    STORAGE          = "s3"
    QUEUE            = "sqs"
    OCR              = "tesseract"
    EMBEDDER         = var.embedder
    EMBED_DIM        = var.embed_dim
    RERANKER         = "llm"
    MODEL            = var.model
    SMALL_MODEL      = var.small_model
    DATABASE_URL     = local.db_url
    DATABASE_IAM     = "true"
    S3_BUCKET        = aws_s3_bucket.files.bucket
    SQS_QUEUE_URL    = aws_sqs_queue.jobs.url
    SECRETS_PATH     = "/${var.name}/"
    DAILY_BUDGET_USD = var.daily_ai_budget_usd
  }
}

resource "random_password" "auth" {
  length  = 48
  special = false
}

resource "random_password" "code" {
  length  = 10
  special = false
}

# Secrets live in Parameter Store, which is free and encrypted. The functions read them when they start.
resource "aws_ssm_parameter" "secret" {
  for_each = nonsensitive(toset(concat(["AUTH_SECRET", "ACCESS_CODE"], var.openai_api_key == "" ? [] : ["OPENAI_API_KEY"])))
  name     = "/${var.name}/${each.key}"
  type     = "SecureString"
  value    = { AUTH_SECRET = random_password.auth.result, ACCESS_CODE = random_password.code.result, OPENAI_API_KEY = var.openai_api_key }[each.key]
}

# ---------------------------------------------------------------- files
resource "aws_s3_bucket" "files" {
  bucket        = "${var.name}-files-${local.account}"
  force_destroy = true # a demo: terraform destroy may delete the files too
}

resource "aws_s3_bucket_public_access_block" "files" {
  bucket                  = aws_s3_bucket.files.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_cors_configuration" "files" {
  bucket = aws_s3_bucket.files.id
  cors_rule {
    allowed_methods = ["PUT"]
    allowed_origins = [trimsuffix(aws_lambda_function_url.api.function_url, "/")]
    allowed_headers = ["content-type", "x-amz-checksum-sha256"]
    max_age_seconds = 3600
  }
}

resource "aws_s3_bucket_notification" "arrived" {
  bucket = aws_s3_bucket.files.id
  queue {
    queue_arn = aws_sqs_queue.jobs.arn
    events    = ["s3:ObjectCreated:Put"]
  }
  depends_on = [aws_sqs_queue_policy.from_s3]
}

# ---------------------------------------------------------------- queue
resource "aws_sqs_queue" "dead" {
  name                      = "${var.name}-dead"
  message_retention_seconds = 1209600 # keep failures for 14 days
}

resource "aws_sqs_queue" "jobs" {
  name                       = "${var.name}-jobs"
  visibility_timeout_seconds = 360 # longer than the worker may run (120 s), so a job is never done twice at the same time
  redrive_policy             = jsonencode({ deadLetterTargetArn = aws_sqs_queue.dead.arn, maxReceiveCount = 3 })
}

resource "aws_sqs_queue_policy" "from_s3" {
  queue_url = aws_sqs_queue.jobs.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow", Principal = { Service = "s3.amazonaws.com" }, Action = "sqs:SendMessage", Resource = aws_sqs_queue.jobs.arn
      Condition = { ArnEquals = { "aws:SourceArn" = aws_s3_bucket.files.arn }, StringEquals = { "aws:SourceAccount" = local.account } }
    }]
  })
}

# ---------------------------------------------------------------- permissions: each function gets only what it uses
data "aws_iam_policy_document" "assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

data "aws_iam_policy_document" "shared" {
  statement {
    sid       = "ReadAndWriteFiles"
    actions   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
    resources = ["${aws_s3_bucket.files.arn}/*"]
  }
  statement {
    sid       = "SignInToTheDatabaseAsTheAppRole"
    actions   = ["rds-db:connect"]
    resources = ["arn:aws:rds-db:${var.region}:${local.account}:dbuser:${data.aws_rds_cluster.db.cluster_resource_id}/docintel_app"]
  }
  statement {
    sid       = "ReadOurSecrets"
    actions   = ["ssm:GetParametersByPath"]
    resources = ["arn:aws:ssm:${var.region}:${local.account}:parameter/${var.name}", "arn:aws:ssm:${var.region}:${local.account}:parameter/${var.name}/*"]
  }
  statement {
    sid       = "UseTheModels"
    actions   = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"]
    resources = ["arn:aws:bedrock:*::foundation-model/amazon.*", "arn:aws:bedrock:*::foundation-model/anthropic.*", "arn:aws:bedrock:*:${local.account}:inference-profile/*"]
  }
}

resource "aws_iam_role" "fn" {
  for_each           = toset(["api", "worker"])
  name               = "${var.name}-${each.key}"
  assume_role_policy = data.aws_iam_policy_document.assume.json
}

resource "aws_iam_role_policy" "shared" {
  for_each = aws_iam_role.fn
  role     = each.value.id
  policy   = data.aws_iam_policy_document.shared.json
}

resource "aws_iam_role_policy" "queue" {
  for_each = { api = ["sqs:SendMessage"], worker = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"] }
  role     = aws_iam_role.fn[each.key].id
  policy   = jsonencode({ Version = "2012-10-17", Statement = [{ Effect = "Allow", Action = each.value, Resource = aws_sqs_queue.jobs.arn }] })
}

resource "aws_iam_role_policy" "logs" {
  for_each = aws_iam_role.fn
  role     = each.value.id
  policy   = jsonencode({ Version = "2012-10-17", Statement = [{ Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = "${aws_cloudwatch_log_group.fn[each.key].arn}:*" }] })
}

# ---------------------------------------------------------------- functions
resource "aws_ecr_repository" "app" {
  name         = var.name
  force_delete = true
}

resource "aws_ecr_lifecycle_policy" "app" {
  repository = aws_ecr_repository.app.name
  policy     = jsonencode({ rules = [{ rulePriority = 1, description = "keep the last 4 images", selection = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 4 }, action = { type = "expire" } }] })
}

resource "aws_cloudwatch_log_group" "fn" {
  for_each          = toset(["api", "worker"])
  name              = "/aws/lambda/${var.name}-${each.key}"
  retention_in_days = 7
}

resource "aws_lambda_function" "api" {
  function_name = "${var.name}-api"
  role          = aws_iam_role.fn["api"].arn
  package_type  = "Image"
  image_uri     = "${aws_ecr_repository.app.repository_url}:api-${var.image_tag}"
  architectures = ["arm64"]
  memory_size   = 1536
  timeout       = 120
  environment { variables = local.settings }
  depends_on = [aws_cloudwatch_log_group.fn]
}

resource "aws_lambda_function" "worker" {
  function_name = "${var.name}-worker"
  role          = aws_iam_role.fn["worker"].arn
  package_type  = "Image"
  image_uri     = "${aws_ecr_repository.app.repository_url}:worker-${var.image_tag}"
  architectures = ["arm64"]
  memory_size   = 1536
  timeout       = 120
  environment { variables = local.settings }
  depends_on = [aws_cloudwatch_log_group.fn]
}

resource "aws_lambda_event_source_mapping" "jobs" {
  event_source_arn        = aws_sqs_queue.jobs.arn
  function_name           = aws_lambda_function.worker.arn
  batch_size              = 1
  function_response_types = ["ReportBatchItemFailures"]
  scaling_config { maximum_concurrency = 3 } # a new account may run 10 functions at once: leave room for the web app
}

# The public address. AWS does not check who calls, so the app does: access code, signed session, rate limit, budget.
resource "aws_lambda_function_url" "api" {
  function_name      = aws_lambda_function.api.function_name
  authorization_type = "NONE"
  invoke_mode        = "RESPONSE_STREAM"
}

resource "aws_lambda_permission" "url" {
  statement_id           = "public-url"
  action                 = "lambda:InvokeFunctionUrl"
  function_name          = aws_lambda_function.api.function_name
  principal              = "*"
  function_url_auth_type = "NONE"
}

resource "aws_lambda_permission" "invoke_via_url" {
  statement_id             = "public-url-invoke"
  action                   = "lambda:InvokeFunction"
  function_name            = aws_lambda_function.api.function_name
  principal                = "*"
  invoked_via_function_url = true
}

# ---------------------------------------------------------------- watching
resource "aws_cloudwatch_metric_alarm" "dead_letters" {
  alarm_name          = "${var.name}-dead-letters"
  alarm_description   = "A document failed every attempt. Look in the ${var.name}-dead queue."
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateNumberOfMessagesVisible"
  dimensions          = { QueueName = aws_sqs_queue.dead.name }
  statistic           = "Maximum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
}

resource "aws_budgets_budget" "month" {
  name         = "${var.name}-month"
  budget_type  = "COST"
  limit_amount = var.monthly_budget_usd
  limit_unit   = "USD"
  time_unit    = "MONTHLY"
  dynamic "notification" {
    for_each = var.alert_email == "" ? [] : [50, 100]
    content {
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value
      threshold_type             = "PERCENTAGE"
      notification_type          = "ACTUAL"
      subscriber_email_addresses = [var.alert_email]
    }
  }
}
