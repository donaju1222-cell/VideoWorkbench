param([switch]$Preflight,[string]$IconPath)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
$pythonExe = if (Test-Path "$projectRoot/.venv/Scripts/python.exe") { "$projectRoot/.venv/Scripts/python.exe" } else { 'python' }
$buildArgs = @("$projectRoot/scripts/prepare_release.py")
if ($Preflight) { $buildArgs += '--preflight' }
if ($IconPath) { $buildArgs += @('--icon', $IconPath) }
& $pythonExe @buildArgs
exit $LASTEXITCODE
