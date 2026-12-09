output "storage_account_name" {
  value = azurerm_storage_account.this.name
}

output "storage_account_id" {
  value = azurerm_storage_account.this.id
}

output "website_url" {
  description = "Public URL of the static website."
  value       = azurerm_storage_account.this.primary_web_endpoint
}

output "blob_endpoint" {
  value = azurerm_storage_account.this.primary_blob_endpoint
}

output "web_container_name" {
  value = "$web"
}

output "staging_container_name" {
  value = azurerm_storage_container.staging.name
}
