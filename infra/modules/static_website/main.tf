locals {
  # Storage account names: 3-24 chars, lowercase alphanumerics only.
  storage_account_name = substr(lower(replace("stweb${var.name_prefix}${var.environment}", "/[^a-zA-Z0-9]/", "")), 0, 24)
}

# Public site: the $web container is served at primary_web_endpoint.
# Kept separate from the function's host storage. Shared keys are disabled;
# Terraform and the function both authenticate with Entra ID.
resource "azurerm_storage_account" "this" {
  name                            = local.storage_account_name
  resource_group_name             = var.resource_group_name
  location                        = var.location
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  account_kind                    = "StorageV2"
  min_tls_version                 = "TLS1_2"
  allow_nested_items_to_be_public = false
  shared_access_key_enabled       = false

  tags = var.tags
}

resource "azurerm_storage_account_static_website" "this" {
  storage_account_id = azurerm_storage_account.this.id
  index_document     = var.index_document
  error_404_document = var.error_404_document
}

# Private container where the function writes new output and validates it
# before copying it into $web.
resource "azurerm_storage_container" "staging" {
  name                  = var.staging_container_name
  storage_account_id    = azurerm_storage_account.this.id
  container_access_type = "private"
}
