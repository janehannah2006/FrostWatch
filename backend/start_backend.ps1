param(
    [int]$Port = 8000,
    [switch]$NoReload
)

$ErrorActionPreference = "Stop"
$BackendDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$PythonExe = Join-Path $BackendDir ".venv\Scripts\python.exe"

if (-not (Test-Path $PythonExe)) {
    throw "Backend virtual environment interpreter not found at $PythonExe"
}

Push-Location $BackendDir
try {
    $uvicornArgs = @("-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "$Port")
    if (-not $NoReload) {
        $uvicornArgs += "--reload"
    }
    & $PythonExe @uvicornArgs
}
finally {
    Pop-Location
}
