# Runs the backend locally at http://localhost:7071/api using backend/.venv
$backend = Join-Path $PSScriptRoot "..\backend" | Resolve-Path
$env:VIRTUAL_ENV = Join-Path $backend ".venv"
$env:PATH = "$env:VIRTUAL_ENV\Scripts;$env:PATH"
Set-Location $backend
func start
