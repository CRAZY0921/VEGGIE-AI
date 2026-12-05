# 停止背景執行的 VeggieAI LINE 機器人和 ngrok

Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
    Where-Object { $_.CommandLine -like "*line_bot.py*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }

Get-Process ngrok -ErrorAction SilentlyContinue | Stop-Process -Force

Write-Host "VeggieAI 機器人已停止。"
