@echo off
chcp 65001 >nul
rem Show whether VeggieAI LINE bot is running
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0status_bot.ps1"
echo.
pause
