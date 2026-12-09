# One-time setup for the NFL prediction infrastructure. Run as a user with
# Owner (or User Access Administrator + Contributor) on the subscription.
#
# Creates:
#   - rg-nfl-prediction-dev / rg-nfl-prediction-prd
#   - Reuses the existing Databricks-Infra GitHub Actions app registration
#     (github-databricks-infra) instead of creating a new identity
#   - Contributor on each resource group (no subscription-wide access)
#   - Role Based Access Control Administrator on each resource group, limited
#     by a condition to the storage data roles Terraform assigns to the function
#   - Storage Blob Data Contributor on the Terraform state account
#   - Federated credentials for the nfl-prediction repo's dev and prd GitHub
#     Environments (the existing ones are tied to the Databricks-Infra repo)
# Safe to re-run: existing resources are reused.

$ErrorActionPreference = "Stop"

$AppName      = "github-databricks-infra"
$Location     = "eastus"
$Environments = @("dev", "prd")

$TfStateResourceGroup  = "rg-tfstate"
$TfStateStorageAccount = "sttfstatechristian001"

# Roles Terraform is allowed to assign (Storage Blob Data Owner, Storage Queue
# Data Contributor, Storage Table Data Contributor, Storage Blob Data Contributor).
$AssignableRoleIds = @(
  "b7e6dc6d-f1e8-4753-8033-0f276bb0955b",
  "974c5e8b-45b9-4653-ba55-5f855dd0fb88",
  "0a9a7e1f-b9d0-4cc4-a60d-0319b160aaa3",
  "ba92f5b4-2d11-453d-a403-e96b0029c9fe"
) -join ", "

$RbacCondition = "((!(ActionMatches{'Microsoft.Authorization/roleAssignments/write'})) OR (@Request[Microsoft.Authorization/roleAssignments:RoleDefinitionId] ForAnyOfAnyValues:GuidEquals {$AssignableRoleIds})) AND ((!(ActionMatches{'Microsoft.Authorization/roleAssignments/delete'})) OR (@Resource[Microsoft.Authorization/roleAssignments:RoleDefinitionId] ForAnyOfAnyValues:GuidEquals {$AssignableRoleIds}))"

$SubscriptionId = az account show --query id -o tsv
$TenantId       = az account show --query tenantId -o tsv

# --- Resource providers (the runner can't register these itself) ----------
foreach ($Namespace in @("Microsoft.Web", "Microsoft.Storage", "Microsoft.Insights", "Microsoft.OperationalInsights", "Microsoft.ManagedIdentity")) {
  az provider register --namespace $Namespace --wait | Out-Null
}

# --- Identity --------------------------------------------------------------
$AppId = az ad app list --display-name $AppName --query "[0].appId" -o tsv
if (-not $AppId) {
  throw "App registration '$AppName' not found. Run the Databricks-Infra azure_identity.ps1 first."
}

$ServicePrincipalObjectId = az ad sp list --filter "appId eq '$AppId'" --query "[0].id" -o tsv
if (-not $ServicePrincipalObjectId) {
  throw "Service principal for '$AppName' not found."
}

# --- Terraform state access ------------------------------------------------
$StorageAccountId = az storage account show `
  --resource-group $TfStateResourceGroup `
  --name $TfStateStorageAccount `
  --query id -o tsv

az role assignment create `
  --assignee-object-id $ServicePrincipalObjectId `
  --assignee-principal-type ServicePrincipal `
  --role "Storage Blob Data Contributor" `
  --scope $StorageAccountId | Out-Null

# --- Per-environment resource groups and access ----------------------------
foreach ($EnvName in $Environments) {
  $ResourceGroup = "rg-nfl-prediction-$EnvName"

  $ResourceGroupId = az group create `
    --name $ResourceGroup `
    --location $Location `
    --tags environment=$EnvName owner=christian project=nfl-prediction managed_by=bootstrap-script `
    --query id -o tsv

  az role assignment create `
    --assignee-object-id $ServicePrincipalObjectId `
    --assignee-principal-type ServicePrincipal `
    --role Contributor `
    --scope $ResourceGroupId | Out-Null

  az role assignment create `
    --assignee-object-id $ServicePrincipalObjectId `
    --assignee-principal-type ServicePrincipal `
    --role "Role Based Access Control Administrator" `
    --scope $ResourceGroupId `
    --condition $RbacCondition `
    --condition-version "2.0" | Out-Null

  $FederationName = "github-nfl-prediction-$EnvName"
  $Existing = az ad app federated-credential list --id $AppId --query "[?name=='$FederationName'].name" -o tsv
  if (-not $Existing) {
    az ad app federated-credential create `
      --id $AppId `
      --parameters (Join-Path $PSScriptRoot "github-nfl-prediction-$EnvName-federation.json") | Out-Null
  }
}

Write-Host ""
Write-Host "Add these as GitHub repository (or environment) variables:"
Write-Host "  AZURE_CLIENT_ID       = $AppId"
Write-Host "  AZURE_TENANT_ID       = $TenantId"
Write-Host "  AZURE_SUBSCRIPTION_ID = $SubscriptionId"
