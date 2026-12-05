# 查看 VeggieAI LINE 機器人是否在執行，並顯示最近的紀錄

Set-Location $PSScriptRoot

$bot = Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
    Where-Object { $_.CommandLine -like "*line_bot.py*" }
$ngrok = Get-Process ngrok -ErrorAction SilentlyContinue
$ollama = Get-Process ollama -ErrorAction SilentlyContinue

function Show-State($name, $running) {
    if ($running) { Write-Host "  [執行中] $name" -ForegroundColor Green }
    else          { Write-Host "  [已停止] $name" -ForegroundColor Red }
}

Write-Host ""
Write-Host "VeggieAI 狀態"
Show-State "Ollama（語言模型）" $ollama
Show-State "LINE 機器人" $bot
Show-State "ngrok（對外連線）" $ngrok
Write-Host ""

if ($bot -and $ngrok -and $ollama) {
    Write-Host "一切正常，LINE 可以查詢。" -ForegroundColor Green
} else {
    Write-Host "有東西沒在跑，請點兩下 start_bot.bat 重新啟動。" -ForegroundColor Yellow
}

foreach ($log in "logs\bot.log", "logs\bot-error.log") {
    if (Test-Path $log) {
        Write-Host ""
        Write-Host "----- $log 最後 10 行 -----"
        Get-Content $log -Tail 10 -Encoding UTF8
    }
}
