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
