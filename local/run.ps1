# Run the NFL prediction pipeline locally.
#
#   .\run.ps1                       # next unplayed week, 5000 sims
#   .\run.ps1 -Week 15 -Seed 42     # specific week, reproducible
#   .\run.ps1 -Sims 10000
#
# Creates a Python 3.11 virtual environment on first run (matching the Function
# App runtime) and reinstalls packages whenever requirements.txt changes.

param(
  [int]$Season,
  [int]$Week,
  [int]$Sims = 5000,
  [int]$Seed
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$Venv   = Join-Path $PSScriptRoot ".venv"
$Python = Join-Path $Venv "Scripts\python.exe"
$Stamp  = Join-Path $Venv "requirements.sha256"

if (-not (Test-Path $Python)) {
  Write-Host "Creating Python 3.11 virtual environment..."
  py -3.11 -m venv $Venv
  if ($LASTEXITCODE -ne 0) { throw "Could not create venv. Is Python 3.11 installed? (py -0 lists versions)" }
}

$Hash = (Get-FileHash requirements.txt -Algorithm SHA256).Hash
$InstalledHash = if (Test-Path $Stamp) { Get-Content $Stamp -Raw } else { "" }
if ($Hash -ne $InstalledHash.Trim()) {
  Write-Host "Installing requirements..."
  & $Python -m pip install --quiet --upgrade pip
  & $Python -m pip install --quiet -r requirements.txt
  if ($LASTEXITCODE -ne 0) { throw "pip install failed" }
  Set-Content -Path $Stamp -Value $Hash -Encoding ascii
}

$PyArgs = @("main.py", "--sims", $Sims)
if ($PSBoundParameters.ContainsKey("Season")) { $PyArgs += @("--season", $Season) }
if ($PSBoundParameters.ContainsKey("Week"))   { $PyArgs += @("--week", $Week) }
if ($PSBoundParameters.ContainsKey("Seed"))   { $PyArgs += @("--seed", $Seed) }

& $Python @PyArgs
exit $LASTEXITCODE
