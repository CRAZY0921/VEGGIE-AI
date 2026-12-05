@echo off
chcp 65001 >nul
cd /d "%~dp0"

rem Make sure Ollama is running
ollama list >nul 2>&1
if errorlevel 1 (
    echo Starting Ollama...
    start "" "%LOCALAPPDATA%\Programs\Ollama\ollama app.exe"
    timeout /t 10 /nobreak >nul
)

rem Start the LINE bot
start "VeggieAI LINE Bot" /min cmd /k python line_bot.py

timeout /t 3 /nobreak >nul

rem Start ngrok tunnel
start "ngrok" /min cmd /k ngrok http --domain=noncelestially-unglistening-lillian.ngrok-free.dev 5000
