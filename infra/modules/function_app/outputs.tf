output "function_app_name" {
  value = azurerm_function_app_flex_consumption.this.name
}

output "function_app_id" {
  value = azurerm_function_app_flex_consumption.this.id
}

output "function_app_default_hostname" {
  value = azurerm_function_app_flex_consumption.this.default_hostname
}

output "storage_account_name" {
  value = azurerm_storage_account.this.name
}

output "identity_principal_id" {
  description = "Principal ID of the function app's user-assigned identity, for granting it access to other resources."
  value       = azurerm_user_assigned_identity.this.principal_id
}

output "identity_client_id" {
  value = azurerm_user_assigned_identity.this.client_id
}

output "application_insights_name" {
  value = azurerm_application_insights.this.name
}
