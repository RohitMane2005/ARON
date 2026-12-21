# Aron — PowerShell Start Script
# Starts both the Python backend and the Vite frontend dev server

Write-Host ""
Write-Host "  ============================================================" -ForegroundColor Cyan
Write-Host "    Aron - AI Desktop Copilot" -ForegroundColor White
Write-Host "    Starting backend and frontend..." -ForegroundColor Gray
Write-Host "  ============================================================" -ForegroundColor Cyan
Write-Host ""

$ProjectRoot = "C:\Users\hp\Desktop\ARON"

# Check .env
if (-not (Test-Path "$ProjectRoot\backend\.env")) {
    Write-Host "  [ERROR] No .env file found in backend\" -ForegroundColor Red
    Write-Host "  Copy backend\.env.example to backend\.env and add your API keys." -ForegroundColor Yellow
    Read-Host "Press Enter to exit"
    exit 1
}

# Start backend
Write-Host "  [1/2] Starting backend (FastAPI on port 8420)..." -ForegroundColor Green
$pythonExe = "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe"
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$ProjectRoot\backend'; & '$pythonExe' -m uvicorn aron.main:app --host 127.0.0.1 --port 8420"

# Wait for backend
Start-Sleep -Seconds 3

# Start frontend
Write-Host "  [2/2] Starting frontend (Vite on port 5173)..." -ForegroundColor Green
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$ProjectRoot\frontend'; npm run dev"

Write-Host ""
Write-Host "  ============================================================" -ForegroundColor Cyan
Write-Host "    Aron is running!" -ForegroundColor White
Write-Host "    Backend:  http://127.0.0.1:8420" -ForegroundColor Gray
Write-Host "    Frontend: http://localhost:5173" -ForegroundColor Gray
Write-Host "  ============================================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "  Both servers started in separate windows." -ForegroundColor Gray
Write-Host "  Press Enter to close this launcher..." -ForegroundColor Gray
Read-Host
