$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
Set-Location $projectRoot
$pythonExe = if (Test-Path "$projectRoot\.venv\Scripts\python.exe") { "$projectRoot\.venv\Scripts\python.exe" } else { 'python' }
& $pythonExe -m pytest -q
exit $LASTEXITCODE
