locals {
  # Storage account names: 3-24 chars, lowercase alphanumerics only.
  storage_account_name = substr(lower(replace("st${var.name_prefix}${var.environment}", "/[^a-zA-Z0-9]/", "")), 0, 24)
  function_app_name    = "func-${var.name_prefix}-${var.environment}"
}

# ---------------------------------------------------------------------------
# Storage: host storage (AzureWebJobsStorage) + deployment package container
# ---------------------------------------------------------------------------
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

resource "azurerm_storage_container" "deployments" {
  name                  = "app-package"
  storage_account_id    = azurerm_storage_account.this.id
  container_access_type = "private"
}

# ---------------------------------------------------------------------------
# Identity the function app uses to reach its storage (no account keys)
# ---------------------------------------------------------------------------
resource "azurerm_user_assigned_identity" "this" {
  name                = "id-${var.name_prefix}-${var.environment}"
  resource_group_name = var.resource_group_name
  location            = var.location

  tags = var.tags
}

resource "azurerm_role_assignment" "storage_blob_owner" {
  scope                = azurerm_storage_account.this.id
  role_definition_name = "Storage Blob Data Owner"
  principal_id         = azurerm_user_assigned_identity.this.principal_id
}

resource "azurerm_role_assignment" "storage_queue_contributor" {
  scope                = azurerm_storage_account.this.id
  role_definition_name = "Storage Queue Data Contributor"
  principal_id         = azurerm_user_assigned_identity.this.principal_id
}

resource "azurerm_role_assignment" "storage_table_contributor" {
  scope                = azurerm_storage_account.this.id
  role_definition_name = "Storage Table Data Contributor"
  principal_id         = azurerm_user_assigned_identity.this.principal_id
}

# ---------------------------------------------------------------------------
# Monitoring
# ---------------------------------------------------------------------------
resource "azurerm_log_analytics_workspace" "this" {
  name                = "log-${var.name_prefix}-${var.environment}"
  resource_group_name = var.resource_group_name
  location            = var.location
  sku                 = "PerGB2018"
  retention_in_days   = var.log_retention_days

  tags = var.tags
}

resource "azurerm_application_insights" "this" {
  name                = "appi-${var.name_prefix}-${var.environment}"
  resource_group_name = var.resource_group_name
  location            = var.location
  workspace_id        = azurerm_log_analytics_workspace.this.id
  application_type    = "web"

  tags = var.tags
}

# ---------------------------------------------------------------------------
# Flex Consumption plan + Function App
# ---------------------------------------------------------------------------
resource "azurerm_service_plan" "this" {
  name                = "asp-${var.name_prefix}-${var.environment}"
  resource_group_name = var.resource_group_name
  location            = var.location
  os_type             = "Linux"
  sku_name            = "FC1"

  tags = var.tags
}

data "azurerm_resource_group" "this" {
  name = var.resource_group_name
}

locals {
  app_settings = merge(
    {
      # Identity-based host storage (shared keys are disabled on the account).
      # There must be NO plain "AzureWebJobsStorage" setting, or the host uses it instead.
      "AzureWebJobsStorage__accountName"      = azurerm_storage_account.this.name
      "AzureWebJobsStorage__credential"       = "managedidentity"
      "AzureWebJobsStorage__clientId"         = azurerm_user_assigned_identity.this.client_id
      "APPLICATIONINSIGHTS_CONNECTION_STRING" = azurerm_application_insights.this.connection_string
    },
    var.app_settings,
  )
}

# Created with azapi rather than azurerm_function_app_flex_consumption: azurerm
# (as of 4.81) silently injects AzureWebJobsStorage and
# DEPLOYMENT_STORAGE_CONNECTION_STRING with an empty AccountKey when storage uses
# a managed identity, which makes the host fail with 403 AuthenticationFailed.
# https://github.com/hashicorp/terraform-provider-azurerm/issues/29149
# azapi sends exactly the settings below.
resource "azapi_resource" "function_app" {
  type      = "Microsoft.Web/sites@2024-04-01"
  name      = local.function_app_name
  parent_id = data.azurerm_resource_group.this.id
  location  = var.location

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.this.id]
  }

  body = {
    kind = "functionapp,linux"
    properties = {
      # Azure returns "serverfarms" in lower case; match it to avoid a diff on every plan.
      serverFarmId = replace(azurerm_service_plan.this.id, "Microsoft.Web/serverFarms", "Microsoft.Web/serverfarms")
      reserved     = true # Linux
      httpsOnly    = true

      siteConfig = {
        minTlsVersion = "1.2"
        cors = {
          allowedOrigins     = var.cors_allowed_origins
          supportCredentials = false
        }
        appSettings = [for name, value in local.app_settings : { name = name, value = value }]
      }

      functionAppConfig = {
        deployment = {
          storage = {
            type  = "blobContainer"
            value = "${azurerm_storage_account.this.primary_blob_endpoint}${azurerm_storage_container.deployments.name}"
            authentication = {
              type                           = "UserAssignedIdentity"
              userAssignedIdentityResourceId = azurerm_user_assigned_identity.this.id
            }
          }
        }
        scaleAndConcurrency = {
          maximumInstanceCount = var.maximum_instance_count
          instanceMemoryMB     = var.instance_memory_in_mb
        }
        runtime = {
          name    = var.runtime_name
          version = var.runtime_version
        }
      }
    }
  }

  # Azure adds the hidden-link tag itself; declaring it avoids a diff on every plan.
  tags = merge(var.tags, {
    "hidden-link: /app-insights-resource-id" = azurerm_application_insights.this.id
  })

  response_export_values = ["properties.defaultHostName"]

  depends_on = [
    azurerm_role_assignment.storage_blob_owner,
    azurerm_role_assignment.storage_queue_contributor,
    azurerm_role_assignment.storage_table_contributor,
  ]
}

# The app used to be azurerm_function_app_flex_consumption.this. Forget that
# state entry without deleting the app; the env roots import it into azapi.
removed {
  from = azurerm_function_app_flex_consumption.this

  lifecycle {
    destroy = false
  }
}
