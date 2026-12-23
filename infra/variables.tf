variable "name" {
  type    = string
  default = "docintel"
}

variable "region" {
  type        = string
  description = "New AWS accounts are tied to one region. See yours at the top right of the console."
}

variable "image_tag" {
  type        = string
  description = "Set by infra/deploy.sh"
}

variable "model" {
  type        = string
  default     = "bedrock_converse:global.amazon.nova-2-lite-v1:0"
  description = "Answers and agent reasoning"
}

variable "small_model" {
  type        = string
  default     = "bedrock_converse:apac.amazon.nova-lite-v1:0"
  description = "Routing, grading, re-ranking. The prefix is the region group: us, eu or apac"
}

variable "embedder" {
  type    = string
  default = "bedrock"
}

variable "embed_dim" {
  type    = number
  default = 512
}

variable "openai_api_key" {
  type        = string
  default     = ""
  sensitive   = true
  description = "Only if model starts with openai:"
}

variable "daily_ai_budget_usd" {
  type        = number
  default     = 1
  description = "The app stops calling models after this much in one day"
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
