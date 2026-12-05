@echo off
chcp 65001 >nul
rem Stop VeggieAI LINE bot + ngrok
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0stop_bot.ps1"
timeout /t 3 >nul
