"""
VeggieAI 的 LINE 入口。

收到 LINE 訊息 -> 呼叫 main.py 的 ask_veggieai() -> 把答案回傳 LINE。
main.py 不需要任何修改。

啟動方式：
    python line_bot.py
然後用 ngrok 把 http://localhost:5000 開放出去，
Webhook 網址填：https://你的ngrok網址/callback
"""

import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import requests
from dotenv import load_dotenv
from flask import Flask, abort, request
from linebot.v3 import WebhookHandler
from linebot.v3.exceptions import InvalidSignatureError
from linebot.v3.messaging import (
    ApiClient,
    ApiException,
    Configuration,
    MessagingApi,
    PushMessageRequest,
    ReplyMessageRequest,
    ShowLoadingAnimationRequest,
    TextMessage,
)
from linebot.v3.webhooks import MessageEvent, TextMessageContent

from main import ask_veggieai, parse_question, refresh_market_data


load_dotenv()

CHANNEL_SECRET = os.getenv("LINE_CHANNEL_SECRET", "").strip()
CHANNEL_ACCESS_TOKEN = os.getenv("LINE_CHANNEL_ACCESS_TOKEN", "").strip()
PORT = int(os.getenv("PORT", "5000"))

if not CHANNEL_SECRET or not CHANNEL_ACCESS_TOKEN:
    raise SystemExit(
        "找不到 LINE 鑰匙！請打開 .env 檔，"
        "填入 LINE_CHANNEL_SECRET 和 LINE_CHANNEL_ACCESS_TOKEN。"
    )

HELP_TEXT = (
    "嗨！我可以幫你查菜價和水果價格 🥬🍌\n\n"
    "直接打字問我就好，例如：\n"
    "・高麗菜多少錢\n"
    "・台北香蕉價格\n"
    "・比較新竹和台北的空心菜\n"
    "・台北進口蘋果多少錢\n\n"
    "可以查的地區：台北、新竹（沒講地區就全部列出來）\n"
    "價格是批發市場的行情，每小時自動更新。"
)

HELP_WORDS = ("說明", "help", "幫助", "怎麼用", "使用說明", "?", "？")

# 群組裡大家會聊別的事，只有看到這些字才回答，避免一直插話
GROUP_TRIGGER_WORDS = (
    "多少錢", "價格", "價錢", "行情", "菜價", "便宜",
) + HELP_WORDS

# 背景自動更新資料的間隔（比 main.py 的快取時間短一點，資料就不會過期）
REFRESH_SECONDS = 50 * 60
RETRY_SECONDS = 5 * 60

app = Flask(__name__)
handler = WebhookHandler(CHANNEL_SECRET)
line_config = Configuration(access_token=CHANNEL_ACCESS_TOKEN)

# 本機語言模型一次處理一個問題，排隊依序回答，
# 也避免多人同時查詢時重複抓取農業部資料。
worker = ThreadPoolExecutor(max_workers=1)


def answer_question(question):
    """呼叫原本的 VeggieAI，錯誤處理和 main.py 的終端機版一致。"""

    if question.strip().lower() in HELP_WORDS:
        return HELP_TEXT

    try:
        return ask_veggieai(question)

    except requests.exceptions.RequestException as e:
        print("API 錯誤：", e)
        return (
            "農業部的資料網站暫時連不上 😥\n"
            "請過幾分鐘再問我一次。"
        )

    except Exception as e:  # 任何錯誤都要回覆，不能讓使用者乾等
        print("處理錯誤：", repr(e))
        return (
            "抱歉，查詢時出了點問題 🙏\n"
            "請稍後再試，或換個方式問問看。"
        )


def should_answer(event, question):
    """一對一聊天每句都回；群組裡只回跟查價有關的訊息。"""

    if event.source.type == "user":
        return True

    return any(word in question for word in GROUP_TRIGGER_WORDS)


def show_loading(api, event):
    """在一對一聊天中顯示「輸入中」動畫（群組不支援，忽略即可）。"""

    user_id = getattr(event.source, "user_id", None)

    if event.source.type != "user" or not user_id:
        return

    try:
        api.show_loading_animation(
            ShowLoadingAnimationRequest(chat_id=user_id, loading_seconds=60)
        )
    except ApiException as e:
        print("顯示讀取動畫失敗：", e.status)


def process_event(event):
    """在背景執行：查價並回覆。"""

    question = event.message.text.strip()
    print(f"\n收到問題：{question}")

    with ApiClient(line_config) as api_client:
        api = MessagingApi(api_client)

        answer = answer_question(question)
        message = TextMessage(text=answer[:5000])

        try:
            api.reply_message(
                ReplyMessageRequest(
                    reply_token=event.reply_token,
                    messages=[message],
                )
            )
            print("已回覆")

        except ApiException as e:
            # reply token 可能因為查太久而過期，改用 push 補送。
            # 注意：push 會占用官方帳號每月免費訊息額度。
            print("回覆失敗，改用推播：", e.status, e.body)

            user_id = getattr(event.source, "user_id", None)
            if user_id:
                try:
                    api.push_message(
                        PushMessageRequest(to=user_id, messages=[message])
                    )
                    print("已推播")
                except ApiException as e2:
                    print("推播也失敗：", e2.status, e2.body)


@handler.add(MessageEvent, message=TextMessageContent)
def handle_text_message(event):
    if not should_answer(event, event.message.text):
        return

    # 先顯示讀取動畫，再丟到背景處理，讓 webhook 立刻回 200 給 LINE
    with ApiClient(line_config) as api_client:
        show_loading(MessagingApi(api_client), event)

    worker.submit(process_event, event)


@app.route("/callback", methods=["POST"])
def callback():
    signature = request.headers.get("X-Line-Signature", "")
    body = request.get_data(as_text=True)

    try:
        handler.handle(body, signature)
    except InvalidSignatureError:
        print("簽章驗證失敗：請確認 .env 的 LINE_CHANNEL_SECRET 是否正確")
        abort(400)

    return "OK"


@app.route("/", methods=["GET"])
def health():
    return "VeggieAI LINE bot is running."


def warm_up_model():
    """啟動時先叫醒語言模型，第一個人查詢就不用等模型載入。"""

    try:
        print("載入語言模型中...")
        parse_question("高麗菜多少錢")
        print("語言模型準備好了")
    except Exception as e:
        print("語言模型載入失敗，請確認 Ollama 有開著：", repr(e))


def keep_data_fresh():
    """背景持續更新農業部資料，使用者查詢時永遠是現成的資料。"""

    while True:
        try:
            print("更新農業部資料中...")
            refresh_market_data()
            print("資料更新完成", time.strftime("%H:%M"))
            wait = REFRESH_SECONDS
        except Exception as e:
            print("資料更新失敗，稍後重試：", repr(e))
            wait = RETRY_SECONDS

        time.sleep(wait)


if __name__ == "__main__":
    threading.Thread(target=keep_data_fresh, daemon=True).start()
    worker.submit(warm_up_model)
    app.run(host="0.0.0.0", port=PORT)
