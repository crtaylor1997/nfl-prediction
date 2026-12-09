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
  description = "Workload prefix; the storage account name is stweb<prefix><env> with non-alphanumerics removed, truncated to 24 chars."
  type        = string
  default     = "nflpred"
}

variable "index_document" {
  type    = string
  default = "index.html"
}

variable "error_404_document" {
  type    = string
  default = "404.html"
}

variable "staging_container_name" {
  type    = string
  default = "staging"
}

variable "tags" {
  type    = map(string)
  default = {}
}
