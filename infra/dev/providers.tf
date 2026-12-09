terraform {

  backend "azurerm" {}

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.0"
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
