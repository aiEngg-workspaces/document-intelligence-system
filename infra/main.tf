# The cloud, one step at a time. Each step adds a file here, and nothing from an earlier step has to change.
#
#   step 2   files_and_queue.tf    S3 and SQS. The program and the database stay on your laptop.
#   step 3   database.sh           Aurora, a Postgres that sleeps when nobody asks.
#   step 5   functions.tf          The program itself. Now you can close the laptop.
#            permissions.tf        Who may do what. Each function gets only what it uses.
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

locals {
  account = data.aws_caller_identity.me.account_id
}

# Before anything else: a warning when money is spent. AWS sends it hours later, so it is a smoke detector, not a fuse.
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
