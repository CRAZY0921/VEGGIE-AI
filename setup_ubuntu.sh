#!/usr/bin/env bash
# =====================================================
# VeggieAI LINE 機器人：Ubuntu 一鍵安裝
#
# 用法（在 VEGGIE-AI 資料夾裡執行）：
#     bash setup_ubuntu.sh
#
# 會做的事：
#   1. 檢查 NVIDIA 顯示卡驅動（沒有的話幫你安裝，裝完要重開機再跑一次）
#   2. 安裝 Python 套件（放在 .venv 虛擬環境裡）
#   3. 安裝 Ollama 並下載 qwen3.5:9b 模型
#   4. 安裝 ngrok 並設定 token
#   5. 設定開機自動啟動（不用登入也會跑，當掉會自動重啟）
#
# 重複執行沒關係，已經裝好的會跳過。
# =====================================================

set -e

NGROK_DOMAIN="noncelestially-unglistening-lillian.ngrok-free.dev"
MODEL_NAME="qwen3.5:9b"
PORT=5000

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RUN_USER="$(whoami)"

step() { echo; echo "========== $1 =========="; }
ok()   { echo "✅ $1"; }
warn() { echo "⚠️  $1"; }

cd "$PROJECT_DIR"

if [ "$RUN_USER" = "root" ]; then
    echo "請不要用 sudo 執行這個腳本，直接用：bash setup_ubuntu.sh"
    exit 1
fi

# -----------------------------------------------------
step "0. 檢查必要檔案"
# -----------------------------------------------------

for f in main.py line_bot.py requirements.txt; do
    if [ ! -f "$f" ]; then
        echo "找不到 $f，請確認是在 VEGGIE-AI 資料夾裡執行。"
        exit 1
    fi
done

if [ ! -f .env ] || ! grep -q '^LINE_CHANNEL_SECRET=.\+' .env \
    || ! grep -q '^LINE_CHANNEL_ACCESS_TOKEN=.\+' .env; then
    echo "找不到 .env，或裡面的 LINE 鑰匙是空的。"
    echo "請把 Windows 上的 .env 複製到這個資料夾：$PROJECT_DIR"
    exit 1
fi

# Windows 複製過來的 .env 可能帶有 \r，順手清掉
sed -i 's/\r$//' .env
ok "檔案都在"

# -----------------------------------------------------
step "1. NVIDIA 顯示卡驅動"
# -----------------------------------------------------

if command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi >/dev/null 2>&1; then
    ok "顯示卡驅動正常"
    nvidia-smi --query-gpu=name,driver_version --format=csv,noheader
else
    warn "沒有偵測到可用的 NVIDIA 驅動。"
    echo "沒有驅動的話，模型只能用 CPU 跑，每次查詢會慢很多。"
    read -r -p "要現在安裝驅動嗎？(Y/n) " answer
    if [ "${answer,,}" != "n" ]; then
        sudo apt update
        sudo apt install -y ubuntu-drivers-common
        sudo ubuntu-drivers install
        echo
        echo "驅動安裝完成，請【重新開機】後，再執行一次：bash setup_ubuntu.sh"
        exit 0
    fi
    warn "跳過驅動安裝，先用 CPU 執行"
fi

# -----------------------------------------------------
step "2. Python 套件"
# -----------------------------------------------------

sudo apt update
sudo apt install -y python3 python3-venv python3-pip curl

if [ ! -d .venv ]; then
    python3 -m venv .venv
fi

.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt
ok "Python 套件安裝完成"

# -----------------------------------------------------
step "3. Ollama 和模型"
# -----------------------------------------------------

if ! command -v ollama >/dev/null 2>&1; then
    # Ollama 官方安裝方式，會自動設定成開機啟動的系統服務
    curl -fsSL https://ollama.com/install.sh | sh
fi

sudo systemctl enable --now ollama
sleep 3

if ollama list | grep -q "^${MODEL_NAME}"; then
    ok "模型 ${MODEL_NAME} 已經下載過了"
else
    echo "下載模型中（約 6GB，需要一點時間）..."
    ollama pull "$MODEL_NAME"
fi
ok "Ollama 準備完成"

# -----------------------------------------------------
step "4. ngrok"
# -----------------------------------------------------

if ! command -v ngrok >/dev/null 2>&1; then
    # ngrok 官方 apt 安裝方式
    curl -sSL https://ngrok-agent.s3.amazonaws.com/ngrok.asc \
        | sudo tee /etc/apt/trusted.gpg.d/ngrok.asc >/dev/null
    echo "deb https://ngrok-agent.s3.amazonaws.com bookworm main" \
        | sudo tee /etc/apt/sources.list.d/ngrok.list >/dev/null
    sudo apt update
    sudo apt install -y ngrok
fi

if ngrok config check >/dev/null 2>&1 \
    && grep -qs "authtoken" "$HOME/.config/ngrok/ngrok.yml"; then
    ok "ngrok token 已經設定過了"
else
    echo "請到 https://dashboard.ngrok.com/get-started/your-authtoken 複製你的 Authtoken"
    read -r -s -p "貼上 Authtoken 後按 Enter（畫面不會顯示）：" NGROK_TOKEN
    echo
    ngrok config add-authtoken "$NGROK_TOKEN"
fi
ok "ngrok 準備完成"

# -----------------------------------------------------
step "5. 設定開機自動啟動"
# -----------------------------------------------------

NGROK_BIN="$(command -v ngrok)"

sudo tee /etc/systemd/system/veggieai-bot.service >/dev/null <<EOF
[Unit]
Description=VeggieAI LINE bot
After=network-online.target ollama.service
Wants=network-online.target ollama.service

[Service]
User=${RUN_USER}
WorkingDirectory=${PROJECT_DIR}
ExecStart=${PROJECT_DIR}/.venv/bin/python line_bot.py
Environment=PYTHONUNBUFFERED=1
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF

sudo tee /etc/systemd/system/veggieai-ngrok.service >/dev/null <<EOF
[Unit]
Description=VeggieAI ngrok tunnel
After=network-online.target veggieai-bot.service
Wants=network-online.target

[Service]
User=${RUN_USER}
ExecStart=${NGROK_BIN} http --domain=${NGROK_DOMAIN} ${PORT} --log=stdout
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable veggieai-bot veggieai-ngrok
sudo systemctl restart veggieai-bot veggieai-ngrok

sleep 8

# -----------------------------------------------------
step "完成！檢查狀態"
# -----------------------------------------------------

for svc in ollama veggieai-bot veggieai-ngrok; do
    if systemctl is-active --quiet "$svc"; then
        ok "$svc 執行中"
    else
        warn "$svc 沒有在執行，查看原因：journalctl -u $svc -n 50"
    fi
done

if curl -fs "http://localhost:${PORT}/" >/dev/null; then
    ok "機器人有回應"
else
    warn "機器人還沒回應，可能還在啟動，等一下再用 LINE 試試"
fi

cat <<'EOF'

以後開機進 Ubuntu 就會自動啟動，不用登入。

常用指令：
  查看機器人的紀錄：  journalctl -u veggieai-bot -f
  改完程式後重啟：    sudo systemctl restart veggieai-bot
  暫時停掉機器人：    sudo systemctl stop veggieai-bot veggieai-ngrok
  取消開機自動啟動：  sudo systemctl disable veggieai-bot veggieai-ngrok
EOF
