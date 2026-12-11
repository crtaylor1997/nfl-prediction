output "resource_group_name" {
  description = "Resource group containing the prd NFL prediction resources."
  value       = data.azurerm_resource_group.this.name
}

output "function_app_name" {
  description = "Name of the prd function app."
  value       = module.function_app.function_app_name
}

output "function_app_url" {
  description = "Base URL of the prd function app."
  value       = "https://${module.function_app.function_app_default_hostname}"
}

output "storage_account_name" {
  description = "Host/deployment storage account for the prd function app."
  value       = module.function_app.storage_account_name
}

output "tags" {
  value = module.tags.tags
}

output "website_url" {
  description = "Public URL of the prd static website."
  value       = module.static_website.website_url
}

output "website_storage_account_name" {
  description = "Storage account hosting the prd static website."
  value       = module.static_website.storage_account_name
}

output "simulate_endpoint" {
  description = "HTTP endpoint the website button calls."
  value       = "https://${module.function_app.function_app_default_hostname}/api/simulate"
}
