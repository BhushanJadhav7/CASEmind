# Launch CaseMind FastAPI gateway and Flask UI locally using .venv (supports conda or venv)
$ErrorActionPreference = "Stop"

$pythonExe = if (Test-Path ".venv\python.exe") {
    ".venv\python.exe"
}
else {
    ".venv\Scripts\python.exe"
}

$apiProc = Start-Process -FilePath $pythonExe `
    -ArgumentList "-m", "uvicorn", "casemind.gateway.main:app", "--host", "127.0.0.1", "--port", "8000" `
    -PassThru

Write-Host "CaseMind API gateway started on http://127.0.0.1:8000 (PID: $($apiProc.Id))"
Write-Host "Starting CaseMind Flask UI on http://127.0.0.1:5000 ..."

try {
    & $pythonExe -m casemind.interface.app
}
finally {
    if (-not $apiProc.HasExited) {
        Stop-Process -Id $apiProc.Id -Force
        Write-Host "Stopped CaseMind API gateway."
    }
}
