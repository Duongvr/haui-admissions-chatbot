@echo off
setlocal EnableExtensions

set "CONDA_ACTIVATE=D:\anoconda\Scripts\activate.bat"
set "WEBUI_URL=http://127.0.0.1:8088/"

if /I "%~1"=="--server" goto SERVER

curl.exe --connect-timeout 1 --max-time 2 -fsS "%WEBUI_URL%" >nul 2>&1
if not errorlevel 1 (
    echo [OK] Open WebUI is already running.
    exit /b 0
)

if not exist "%CONDA_ACTIVATE%" (
    echo [ERROR] Cannot find "%CONDA_ACTIVATE%".
    exit /b 1
)

echo Launching Open WebUI in a minimized window...
start "HAUI - Open WebUI Server" /min "%ComSpec%" /d /c ""%~f0" --server"

set /a COUNT=0
:WAIT
curl.exe --connect-timeout 1 --max-time 2 -fsS "%WEBUI_URL%" >nul 2>&1
if not errorlevel 1 (
    echo [OK] Open WebUI is ready.
    exit /b 0
)
set /a COUNT+=1
if %COUNT% GEQ 90 (
    echo [ERROR] Open WebUI did not respond within 90 seconds.
    exit /b 1
)
timeout /t 1 /nobreak >nul
goto WAIT

:SERVER
if not exist "%CONDA_ACTIVATE%" (
    echo [ERROR] Cannot find "%CONDA_ACTIVATE%".
    exit /b 1
)
call "%CONDA_ACTIVATE%" haui_env
if errorlevel 1 (
    echo [ERROR] Cannot activate Conda environment haui_env.
    exit /b 1
)
cd /d "%~dp0.."
echo Starting Open WebUI server on 127.0.0.1:8088...
open-webui serve --host 127.0.0.1 --port 8088
exit /b %errorlevel%
