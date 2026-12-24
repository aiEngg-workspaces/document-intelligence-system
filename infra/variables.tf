variable "name" {
  type    = string
  default = "docintel"
}

variable "region" {
  type        = string
  description = "New AWS accounts are tied to one region. See yours at the top right of the console."
}

variable "monthly_budget_usd" {
  type        = number
  default     = 5
  description = "AWS sends an email at 50% and 100%. It is a warning, not a stop"
}

variable "alert_email" {
  type    = string
  default = ""
}

locals {
  web_origins = ["http://localhost:8000"] # step 5 adds the public address
}
