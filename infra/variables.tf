variable "region" {
  description = "AWS region. Check that EKS, RDS and your chosen Bedrock embedding model are offered there."
  type        = string
  default     = "us-east-1"
}

variable "github_repository" {
  description = "owner/name of the repository allowed to deploy"
  type        = string
  validation {
    condition     = can(regex("^[\\w.-]+/[\\w.-]+$", var.github_repository))
    error_message = "Use the form owner/name."
  }
}

variable "alert_email" {
  description = "Receives budget and queue alerts"
  type        = string
}

variable "monthly_budget_usd" {
  description = "An email goes out when spending passes 50% and 100% of this"
  type        = number
  default     = 50
}

variable "kubernetes_version" {
  description = "Pick one in EKS standard support: extended support costs much more per hour"
  type        = string
}

variable "node_type" {
  type    = string
  default = "t3.medium"
}

variable "protect_data" {
  description = "true for real use: keeps a final database snapshot and refuses to delete stored files"
  type        = bool
  default     = false
}
