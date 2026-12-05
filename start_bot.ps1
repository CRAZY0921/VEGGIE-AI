# 在背景啟動 VeggieAI LINE 機器人和 ngrok（不開任何視窗）
# 紀錄會寫在 logs 資料夾裡。已經在跑的話不會重複啟動。

$NgrokDomain = "noncelestially-unglistening-lillian.ngrok-free.dev"
$Port = 5000

Set-Location $PSScriptRoot
New-Item -ItemType Directory -Force logs | Out-Null

# 讓 Python 的紀錄即時寫入檔案，並用 UTF-8 避免中文或表情符號出錯
$env:PYTHONUNBUFFERED = "1"
$env:PYTHONUTF8 = "1"

# 1. 確認 Ollama 有在跑
& ollama list *> $null
if ($LASTEXITCODE -ne 0) {
    Start-Process "$env:LOCALAPPDATA\Programs\Ollama\ollama app.exe"
    Start-Sleep -Seconds 10
}

# 2. 啟動機器人
$bot = Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
    Where-Object { $_.CommandLine -like "*line_bot.py*" }

if (-not $bot) {
    Start-Process python -ArgumentList "line_bot.py" -WindowStyle Hidden `
        -RedirectStandardOutput "logs\bot.log" `
        -RedirectStandardError "logs\bot-error.log"
    Start-Sleep -Seconds 3
}

# 3. 啟動 ngrok
if (-not (Get-Process ngrok -ErrorAction SilentlyContinue)) {
    Start-Process ngrok -ArgumentList "http", "--domain=$NgrokDomain", "$Port", "--log=stdout" `
        -WindowStyle Hidden `
        -RedirectStandardOutput "logs\ngrok.log" `
        -RedirectStandardError "logs\ngrok-error.log"
}
