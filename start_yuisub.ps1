$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$python = Join-Path $PSScriptRoot '.venv\Scripts\pythonw.exe'
if (-not (Test-Path -LiteralPath $python)) {
    throw '未找到独立虚拟环境。请先在此目录创建 .venv 并安装 requirements.txt。'
}
Start-Process -FilePath $python -ArgumentList 'run.py' -WorkingDirectory $PSScriptRoot
