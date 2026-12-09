module "tags" {
  source = "../modules/tags"

  environment = "dev"
  owner       = "christian"
  project     = "nfl-prediction"

  extra_tags = {
    cost_control = "destroy-after-use"
  }
}

# Created outside Terraform by scripts/bootstrap.ps1; the GitHub runner only
# has Contributor on this resource group, not the subscription.
data "azurerm_resource_group" "this" {
  name = "rg-nfl-prediction-dev"
}

module "static_website" {
  source = "../modules/static_website"

  environment         = "dev"
  location            = data.azurerm_resource_group.this.location
  resource_group_name = data.azurerm_resource_group.this.name
  name_prefix         = "nflpred-christian"

  tags = module.tags.tags
}

module "function_app" {
  source = "../modules/function_app"

  environment         = "dev"
  location            = data.azurerm_resource_group.this.location
  resource_group_name = data.azurerm_resource_group.this.name
  name_prefix         = "nflpred-christian"

  runtime_name           = "python"
  runtime_version        = "3.11"
  maximum_instance_count = 40

  # Read by the function code. The timer trigger can use the schedule as
  # schedule="%PREDICTION_SCHEDULE%" (NCRONTAB, UTC).
  app_settings = {
    "PREDICTION_SCHEDULE"    = "0 0 12 * * *"
    "SITE_STORAGE_ACCOUNT"   = module.static_website.storage_account_name
    "SITE_BLOB_ENDPOINT"     = module.static_website.blob_endpoint
    "SITE_STAGING_CONTAINER" = module.static_website.staging_container_name
    "SITE_WEB_CONTAINER"     = module.static_website.web_container_name
  }

  tags = module.tags.tags
}

# Lets the function write to staging, validate, then publish into $web.
resource "azurerm_role_assignment" "function_site_writer" {
  scope                = module.static_website.storage_account_id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = module.function_app.identity_principal_id
}
