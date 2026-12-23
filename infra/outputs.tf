output "url" { value = aws_lambda_function_url.api.function_url }

output "access_code" {
  value     = random_password.code.result
  sensitive = true
}

output "repository" { value = aws_ecr_repository.app.repository_url }
output "bucket" { value = aws_s3_bucket.files.bucket }
output "database_host" { value = data.aws_rds_cluster.db.endpoint }
