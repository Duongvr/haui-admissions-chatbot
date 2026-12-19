@echo off
setlocal EnableExtensions

where ollama >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Ollama was not found in PATH.
    exit /b 1
)

if /I "%~1"=="--server" (
    echo Starting Ollama server...
    ollama serve
    exit /b %errorlevel%
)

curl.exe --connect-timeout 1 --max-time 2 -fsS http://127.0.0.1:11434/api/tags >nul 2>&1
if not errorlevel 1 (
    echo [OK] Ollama is already running.
    exit /b 0
)

echo Launching Ollama server in a minimized window...
start "HAUI - Ollama Server" /min "%ComSpec%" /d /c ""%~f0" --server"

set /a COUNT=0
:WAIT
curl.exe --connect-timeout 1 --max-time 2 -fsS http://127.0.0.1:11434/api/tags >nul 2>&1
if not errorlevel 1 (
    echo [OK] Ollama API is ready.
    exit /b 0
)
set /a COUNT+=1
if %COUNT% GEQ 90 (
    echo [ERROR] Ollama did not respond within 90 seconds.
    exit /b 1
)
timeout /t 1 /nobreak >nul
goto WAIT
