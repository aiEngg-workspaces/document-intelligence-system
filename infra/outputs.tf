output "url" { value = aws_lambda_function_url.api.function_url }

output "access_code" {
  value     = random_password.code.result
  sensitive = true
}

output "repository" { value = aws_ecr_repository.app.repository_url }
output "bucket" { value = aws_s3_bucket.files.bucket }
output "database_host" { value = data.aws_rds_cluster.db.endpoint }

output "settings" {
  description = "Paste this into .env, and the same program uses S3 and SQS"
  value       = <<-EOT
    STORAGE=s3
    QUEUE=sqs
    AWS_REGION=${var.region}
    S3_BUCKET=${aws_s3_bucket.files.bucket}
    SQS_QUEUE_URL=${aws_sqs_queue.jobs.url}
  EOT
}
