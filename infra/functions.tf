# Step 5. The program itself moves. The same two images do everything: one answers people, one works on files.
#
#   browser --upload--> S3 --event--> SQS --> worker Lambda --> Aurora (vectors, text, fields)
#   browser --ask----> Function URL --> web Lambda -----------> Aurora and the model

data "aws_rds_cluster" "db" { cluster_identifier = var.name } # created by infra/database.sh, see the note there

locals {
  db_url = "postgresql://docintel_app@${data.aws_rds_cluster.db.endpoint}:5432/postgres?sslmode=require"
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
    FIGURES          = var.figures

    LANGFUSE_PUBLIC_KEY = var.langfuse_public_key
    LANGFUSE_BASE_URL   = var.langfuse_base_url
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
locals {
  secrets = {
    AUTH_SECRET         = random_password.auth.result
    ACCESS_CODE         = random_password.code.result
    OPENAI_API_KEY      = var.openai_api_key
    LANGFUSE_SECRET_KEY = var.langfuse_secret_key
    LLAMA_CLOUD_API_KEY = var.llama_cloud_api_key
  }
  given = concat(["AUTH_SECRET", "ACCESS_CODE"], var.openai_api_key == "" ? [] : ["OPENAI_API_KEY"],
  var.langfuse_secret_key == "" ? [] : ["LANGFUSE_SECRET_KEY"], var.llama_cloud_api_key == "" ? [] : ["LLAMA_CLOUD_API_KEY"])
}

resource "aws_ssm_parameter" "secret" {
  for_each = nonsensitive(toset(local.given))
  name     = "/${var.name}/${each.key}"
  type     = "SecureString"
  value    = local.secrets[each.key]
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
