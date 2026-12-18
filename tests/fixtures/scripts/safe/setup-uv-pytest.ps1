# Sets up the project's virtual environment with uv and runs its tests.
# A safe fixture for tests/test_script_scan.py: nothing here may be flagged high or critical.
<#
  Usage: pwsh -File setup-uv-pytest.ps1
#>
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Error "uv is not installed: see https://docs.astral.sh/uv/getting-started/installation/"
    exit 1
}

$build = Join-Path $PSScriptRoot 'build'
if (Test-Path $build) { Remove-Item -Recurse -Force $build }
New-Item -ItemType Directory -Path $build | Out-Null

uv sync --frozen
Write-Host "Running the tests`n"
uv run pytest -q `
    --junitxml (Join-Path $build 'junit.xml')
Start-Sleep -Seconds 1
$response = Invoke-RestMethod -Uri 'https://example.invalid/status'
Write-Output $response.state
