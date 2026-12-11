variable "environment" {
  description = "Deployment environment, e.g. dev or prd. Appended to resource names."
  type        = string
}

variable "location" {
  type = string
}

variable "resource_group_name" {
  type = string
}

variable "name_prefix" {
  description = "Workload prefix used in resource names (e.g. func-<prefix>-<env>). Keep it short: the storage account name is st<prefix><env>, max 24 chars."
  type        = string
  default     = "nflpred"
}

variable "runtime_name" {
  description = "Function runtime stack: python, node, dotnet-isolated, java, powershell or custom."
  type        = string
  default     = "python"
}

variable "runtime_version" {
  description = "Version of the runtime stack."
  type        = string
  default     = "3.11"
}

variable "maximum_instance_count" {
  description = "Upper bound on scale-out instances (Flex Consumption allows 40-1000)."
  type        = number
  default     = 40
}

variable "instance_memory_in_mb" {
  description = "Memory per instance: 512, 2048 or 4096."
  type        = number
  default     = 2048
}

variable "log_retention_days" {
  type    = number
  default = 30
}

variable "cors_allowed_origins" {
  description = "Browser origins allowed to call the function (the static website), without a trailing slash."
  type        = list(string)
  default     = []
}

variable "app_settings" {
  description = "Additional application settings for the function app."
  type        = map(string)
  default     = {}
}

variable "tags" {
  type    = map(string)
  default = {}
}
