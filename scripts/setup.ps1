param([switch]$AI, [switch]$Quality, [switch]$Dev)
$ErrorActionPreference = "Stop"
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    if (!(Test-Path .venv\Scripts\python.exe)) {
        if ($env:GITHUB_ACTIONS) {
            python -m venv .venv
        } else {
            py -3.12 -m venv .venv
        }
        if ($LASTEXITCODE) { throw "Install Python 3.12 with the Python launcher." }
    }
    $options = @()
    if ($AI) { $options += "--ai" }
    if ($Quality) { $options += "--quality" }
    if ($Dev) { $options += "--dev" }
    & .venv\Scripts\python.exe scripts\setup.py @options
    if ($LASTEXITCODE) { throw "Setup failed. Check the output above." }
} finally {
    Pop-Location
}
