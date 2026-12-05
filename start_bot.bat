@echo off
rem Start VeggieAI LINE bot + ngrok in the background (no windows)
powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0start_bot.ps1"
