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

  # The website's button calls POST /api/simulate from the browser.
  cors_allowed_origins = [trimsuffix(module.static_website.website_url, "/")]

  # Read by the function code.
  app_settings = {
    "COOLDOWN_MINUTES"       = "10"
    "SITE_STORAGE_ACCOUNT"   = module.static_website.storage_account_name
    "SITE_BLOB_ENDPOINT"     = module.static_website.blob_endpoint
    "SITE_STAGING_CONTAINER" = module.static_website.staging_container_name
    "SITE_WEB_CONTAINER"     = module.static_website.web_container_name
  }

  tags = module.tags.tags
}

locals {
  # Object ID of the GitHub Actions service principal (github-databricks-infra).
  # Hardcoded rather than read from azurerm_client_config so a local apply
  # doesn't move this assignment to whoever ran Terraform.
  github_runner_object_id = "c573d148-d3e1-43df-959f-ccd2d85e9f31"
}

# Lets the function write to staging, validate, then publish into $web.
resource "azurerm_role_assignment" "function_site_writer" {
  scope                = module.static_website.storage_account_id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = module.function_app.identity_principal_id
}

# Lets the deploy pipeline upload the website files into $web.
resource "azurerm_role_assignment" "runner_site_deployer" {
  scope                = module.static_website.storage_account_id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = local.github_runner_object_id
  principal_type       = "ServicePrincipal"
}

# One-time migration: the existing dev Function App was created with
# azurerm_function_app_flex_consumption. Import it into the azapi resource so it
# is updated in place, not recreated. Safe to delete after the first apply.
import {
  to = module.function_app.azapi_resource.function_app
  id = "${data.azurerm_resource_group.this.id}/providers/Microsoft.Web/sites/func-nflpred-christian-dev"
}
