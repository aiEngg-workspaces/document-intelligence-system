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
