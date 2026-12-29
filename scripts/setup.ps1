$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
Set-Location $projectRoot
python -m venv .venv
if ($LASTEXITCODE -ne 0) { throw '创建 Python 虚拟环境失败' }
& "$projectRoot\.venv\Scripts\python.exe" -m pip install -e '.[dev]'
if ($LASTEXITCODE -ne 0) { throw '依赖安装失败' }
