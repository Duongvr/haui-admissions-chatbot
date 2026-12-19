@echo off
setlocal EnableExtensions
title HAUI Admissions - Startup

cd /d "%~dp0"

set "OLLAMA_URL=http://127.0.0.1:11434/api/tags"
set "WEBUI_URL=http://127.0.0.1:8088/"
set "MAX_WAIT=90"

echo.
echo ==========================================
echo       HAUI ADMISSIONS CHATBOT
echo       PARALLEL STARTUP
echo ==========================================
echo.

if not exist "%~dp0start_ollama.bat" goto FILE_ERROR
if not exist "%~dp0start_webui.bat" goto FILE_ERROR

set "START_OLLAMA=0"
set "START_WEBUI=0"

curl.exe --connect-timeout 1 --max-time 2 -fsS "%OLLAMA_URL%" >nul 2>&1
if errorlevel 1 set "START_OLLAMA=1"

curl.exe --connect-timeout 1 --max-time 2 -fsS "%WEBUI_URL%" >nul 2>&1
if errorlevel 1 set "START_WEBUI=1"

if "%START_OLLAMA%"=="0" echo [OK] Ollama is already running.
if "%START_WEBUI%"=="0" echo [OK] Open WebUI is already running.

if "%START_OLLAMA%"=="1" (
    echo [1/2] Launching Ollama...
    start "HAUI - Ollama Server" /min "%ComSpec%" /d /c ""%~dp0start_ollama.bat" --server"
)

if "%START_WEBUI%"=="1" (
    echo [2/2] Launching Open WebUI...
    start "HAUI - Open WebUI Server" /min "%ComSpec%" /d /c ""%~dp0start_webui.bat" --server"
)

echo.
echo Waiting for services (started in parallel)...
set /a ELAPSED=0
set "OLLAMA_READY=0"
set "WEBUI_READY=0"

:CHECK_SERVICES
if "%OLLAMA_READY%"=="0" (
    curl.exe --connect-timeout 1 --max-time 2 -fsS "%OLLAMA_URL%" >nul 2>&1
    if not errorlevel 1 set "OLLAMA_READY=1"
)
if "%WEBUI_READY%"=="0" (
    curl.exe --connect-timeout 1 --max-time 2 -fsS "%WEBUI_URL%" >nul 2>&1
    if not errorlevel 1 set "WEBUI_READY=1"
)

if "%OLLAMA_READY%"=="1" if "%WEBUI_READY%"=="1" goto ALL_READY

set /a ELAPSED+=1
if %ELAPSED% GEQ %MAX_WAIT% goto START_TIMEOUT

echo   Ollama: %OLLAMA_READY%   WebUI: %WEBUI_READY%   (%ELAPSED%/%MAX_WAIT%s)
timeout /t 1 /nobreak >nul
goto CHECK_SERVICES

:ALL_READY
echo.
echo [OK] Ollama API is responding.
echo [OK] Open WebUI is responding.
echo Opening browser...
start "" "%WEBUI_URL%"
echo.
echo Startup completed. This window will close in 3 seconds.
timeout /t 3 /nobreak >nul
exit /b 0

:FILE_ERROR
echo [ERROR] Missing start_ollama.bat or start_webui.bat.
pause
exit /b 1

:START_TIMEOUT
echo.
echo [ERROR] Startup timed out after %MAX_WAIT% seconds.
echo Ollama ready: %OLLAMA_READY%
echo Open WebUI ready: %WEBUI_READY%
echo Check the minimized server windows for the actual error.
pause
exit /b 1
