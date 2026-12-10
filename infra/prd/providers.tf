terraform {

  backend "azurerm" {}

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.0"
    }
    azapi = {
      source  = "Azure/azapi"
      version = "~> 2.0"
    }
  }
}

provider "azurerm" {
  features {}
  storage_use_azuread = true

  # The runner can't register resource providers at subscription scope;
  # scripts/bootstrap.ps1 registers the ones this config needs.
  resource_provider_registrations = "none"
}

# Used for the Function App (see modules/function_app/main.tf). Authenticates
# with the same ARM_* environment variables / Azure CLI login as azurerm.
provider "azapi" {}
