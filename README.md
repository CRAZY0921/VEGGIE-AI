# VeggieAI 🥬 LINE 菜價查詢機器人

用 LINE 直接問「高麗菜多少錢」，就能查到台灣批發市場最新的蔬果價格。

```
🥬 高麗菜｜批發參考價

📍 台北一｜12月4日（今天）
每台斤 約 9.3 元
（每公斤 15.6 元，交易量 約 25 萬公斤）

📍 台北二｜12月4日（今天）
每台斤 約 10.6 元
（每公斤 17.6 元，交易量 約 9.9 萬公斤）

💡 台北一最便宜
```

## 功能

- 用自然的口語提問，例如「新竹香蕉價格」、「比較新竹和台北的空心菜」、「台北進口蘋果多少錢」
- 認得常見的俗名，例如高麗菜 → 甘藍、空心菜 → 蕹菜、地瓜 → 甘薯
- 可以指定品種（如「紫色高麗菜」）或產地（進口／國產）
- 支援台北一、台北二批發市場；新竹以鄰近的桃園農產市場作為參考
- 多個市場時自動標出最便宜的地方
- 在 LINE 群組裡只回應跟查價有關的訊息，不會一直插話

## 運作方式

```
LINE 使用者
   ↓ 傳訊息
LINE Messaging API ──webhook──▶ ngrok ──▶ line_bot.py (Flask)
                                              ↓
                                          main.py
                                    ┌─────────┴─────────┐
                          Ollama 本機語言模型      農業部開放資料 API
                          （理解問題、辨識品項）    （批發市場交易行情）
```

- **語言模型只負責理解問題**，價格全部來自農業部的真實交易資料，不會由模型編造
- 價格依交易量加權平均，並排除交易量占比過低的品項
- 交易資料在背景每 50 分鐘自動更新

資料來源：[農業部資料開放平臺｜農產品交易行情](https://data.moa.gov.tw/)

## 檔案說明

| 檔案 | 用途 |
|---|---|
| `main.py` | 查價核心：理解問題、抓資料、計算價格、組合回覆。可單獨在終端機執行 |
| `line_bot.py` | LINE 入口：接收 webhook、呼叫 `main.py`、回覆訊息 |
| `start_bot.bat` | Windows：在背景啟動機器人和 ngrok（不開視窗，紀錄寫在 `logs/`） |
| `stop_bot.bat` | Windows：停止背景執行的機器人和 ngrok |
| `status_bot.bat` | Windows：查看機器人是否在執行，以及最近的紀錄 |
| `setup_ubuntu.sh` | Ubuntu：一鍵安裝並設定成開機自動啟動的系統服務 |
| `test_api.py` | 測試農業部 API 連線 |

## 自己架一個

### 需要準備

- [LINE Developers](https://developers.line.biz/) 的 Messaging API channel（取得 Channel secret 和 Channel access token）
- [Ollama](https://ollama.com/) 與 `qwen3.5:9b` 模型（建議使用 NVIDIA 顯示卡）
- [ngrok](https://ngrok.com/) 帳號（免費方案即可，用來取得固定的 HTTPS 網址）

### 安裝

```bash
pip install -r requirements.txt
ollama pull qwen3.5:9b
```

把 `.env.example` 複製成 `.env`，填入 LINE 的兩把鑰匙。

### 執行

```bash
python line_bot.py
ngrok http --domain=你的網域.ngrok-free.dev 5000
```

在 LINE Developers 的 Messaging API 設定中，將 Webhook URL 設為 `https://你的網域.ngrok-free.dev/callback`，並開啟 Use webhook。

Windows 也可以直接點兩下 `start_bot.bat` 在背景啟動（ngrok 網域寫在 `start_bot.ps1` 裡）；Ubuntu 執行 `bash setup_ubuntu.sh` 會設定成開機自動啟動的系統服務。

只想在終端機測試、不接 LINE 的話：

```bash
python main.py
```

## 注意

- 顯示的是**批發市場價格**，菜市場或超市的零售價通常會比較高
- 機器人跑在自己的電腦上，電腦關機或睡眠時就無法回應
