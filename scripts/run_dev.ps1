param([switch]$Smoke)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
$pythonExe = if (Test-Path "$projectRoot\.venv\Scripts\python.exe") { "$projectRoot\.venv\Scripts\python.exe" } else { 'python' }
$env:PYTHONPATH = "$projectRoot\src"
$arguments = @('-m','video_workbench','--channel','dev')
if ($Smoke) { $arguments += '--smoke' }
& $pythonExe @arguments
exit $LASTEXITCODE
