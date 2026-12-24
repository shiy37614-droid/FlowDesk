$ErrorActionPreference = 'Stop'

$BackendRoot = Split-Path -Parent $PSScriptRoot
Set-Location $BackendRoot

$Python = Join-Path $BackendRoot '.venv\Scripts\python.exe'
if (-not (Test-Path $Python)) {
    $PythonCommand = Get-Command python -ErrorAction Stop
    $Python = $PythonCommand.Source
}

& $Python -m app.jobs.email_worker
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}
