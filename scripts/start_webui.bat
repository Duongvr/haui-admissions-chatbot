@echo off
title HAUI Admissions Chatbot - Open WebUI

REM Bật môi trường Conda rồi chuyển về thư mục gốc dự án.
call D:\anoconda\Scripts\activate.bat haui_env
cd /d "%~dp0.."

echo Dang khoi dong Open WebUI...

REM Chạy Open WebUI trên cổng 8088 trong cửa sổ riêng.
start "Open WebUI" cmd /k "open-webui serve --host 127.0.0.1 --port 8088"

echo Doi Open WebUI khoi dong...
timeout /t 15 /nobreak >nul

REM Mở giao diện trên trình duyệt sau khi chờ khởi động.
start http://127.0.0.1:8088

exit