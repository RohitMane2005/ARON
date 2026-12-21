@echo off
:: Aron — Start Script
:: Starts both the Python backend and the Vite frontend dev server

echo ============================================================
echo   Aron — AI Desktop Copilot
echo   Starting backend and frontend...
echo ============================================================
echo.

:: Check if .env exists
if not exist "backend\.env" (
    echo [ERROR] No .env file found in backend\
    echo Copy backend\.env.example to backend\.env and add your API keys.
    pause
    exit /b 1
)

:: Start backend in a new window
echo [1/2] Starting backend (FastAPI + uvicorn on port 8420)...
start "Aron Backend" cmd /k "cd backend && "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" -m uvicorn aron.main:app --host 127.0.0.1 --port 8420"

:: Wait a moment for backend to start
timeout /t 3 /nobreak > nul

:: Start frontend in a new window  
echo [2/2] Starting frontend (Vite on port 5173)...
start "Aron Frontend" cmd /k "cd frontend && npm run dev"

echo.
echo ============================================================
echo   Aron is starting!
echo   Backend:  http://127.0.0.1:8420
echo   Frontend: http://localhost:5173
echo ============================================================
echo.
echo Both servers started in separate windows.
echo Press any key to exit this launcher...
pause > nul
