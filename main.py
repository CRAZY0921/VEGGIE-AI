
from ollama import chat
from datetime import date, timedelta
import json
import requests
import threading
import time


DEBUG = True
MODEL_NAME = "qwen3.5:9b"
API_URL = (
    "https://data.moa.gov.tw/Service/OpenData/"
    "FromM/FarmTransData.aspx"
)

SEARCH_DAYS = 14
CACHE_SECONDS = 3600

cached_data = None
last_fetch_time = 0

# 多人同時查詢時，避免重複抓取農業部資料
cache_lock = threading.Lock()

# 市場代號
MARKETS = {
    "338": "桃農",
    "109": "台北一",
    "104": "台北二",
}

# 常見農產品名稱對應
VEGETABLE_ALIASES = {
    "高麗菜": "甘藍",
    "空心菜": "蕹菜",
    "地瓜": "甘薯",
    "青江菜": "青江白菜",
    "青梗白菜": "青江白菜",
}


def debug_print(*args):
    if DEBUG:
        print(*args)

def to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0

def date_key(date_string):
    """民國日期排序用，例如 115.10.07。"""
    try:
        return tuple(
            int(part)
            for part in str(date_string).replace("/", ".").split(".")
        )
    except (ValueError, TypeError):
        return (0, 0, 0)

def fetch_market_data():

    all_data = []

    with requests.Session() as session:

        for days_ago in range(SEARCH_DAYS):

            target_date = date.today() - timedelta(days=days_ago)

            roc_date = (
                f"{target_date.year - 1911}."
                f"{target_date.month:02d}."
                f"{target_date.day:02d}"
            )

            params = {
                "StartDate": roc_date,
                "EndDate": roc_date,
            }

            response = session.get(
                API_URL,
                params=params,
                timeout=30,
            )

            response.raise_for_status()

            data = response.json()

            if not isinstance(data, list):
                raise ValueError("API 回傳格式不正確")

            debug_print(
                "正在檢查日期：",
                roc_date,
                "資料筆數：",
                len(data),
            )

            valid_data = []

            for item in data:

                market_code = str(
                    item.get("市場代號", "")
                )

                crop_code = item.get("作物代號")

                price = to_float(
                    item.get("平均價")
                )

                volume = to_float(
                    item.get("交易量")
                )

                if (
                    market_code in MARKETS
                    and crop_code not in (None, "rest")
                    and price > 0
                    and volume > 0
                ):
                    valid_data.append(item)

            all_data.extend(valid_data)

            debug_print(
                "加入有效資料：",
                len(valid_data),
                "筆",
            )

    debug_print(
        "總有效資料筆數：",
        len(all_data),
    )

    return all_data

def get_market_data():

    global cached_data, last_fetch_time

    with cache_lock:

        now = time.monotonic()

        if (
            cached_data is None
            or now - last_fetch_time >= CACHE_SECONDS
        ):

            new_data = fetch_market_data()

            cached_data = new_data
            last_fetch_time = time.monotonic()

        return cached_data

def refresh_market_data():
    """強制重新抓取資料（給背景自動更新用）。

    抓取期間不鎖定，舊資料照常可以查詢，抓完再一次替換。
    """

    global cached_data, last_fetch_time

    new_data = fetch_market_data()

    with cache_lock:
        cached_data = new_data
        last_fetch_time = time.monotonic()

    return new_data

def get_requested_markets(question):

    normalized_question = question.replace("臺", "台")

    selected = []

    # 新竹使用桃農市場作為鄰近批發行情參考
    if "新竹" in normalized_question:
        selected.append(("338", "新竹參考"))

    has_taipei_one = "台北一" in normalized_question
    has_taipei_two = "台北二" in normalized_question

    if has_taipei_one or has_taipei_two:

        if has_taipei_one:
            selected.append(("109", "台北"))

        if has_taipei_two:
            selected.append(("104", "台北"))

    elif "台北" in normalized_question:

        selected.append(("109", "台北"))
        selected.append(("104", "台北"))

    return selected

def parse_question(question):

    system_prompt = """
你是一個台灣農產品查價助手。

你的工作是辨識使用者想查詢的農產品。

支援：
- 蔬菜
- 水果
- 其他農產品

你只負責辨識問題，不負責提供價格。

請輸出五個欄位：

1. intent
2. vegetable
3. display_name
4. variant
5. imported


【intent 規則】

get_price：
任何與農產品價格、行情、價格比較有關的問題。

vegetable_info：
詢問農產品知識，例如營養、保存方式。

unknown：
與農產品無關或無法理解的問題。

以下都必須判斷為 get_price：

- 高麗菜多少錢
- 香蕉價格
- 最近蘋果行情如何
- 比較新竹和台北的香蕉價格
- 台北一和台北二的高麗菜哪個便宜
- 新竹和台北的高麗菜差多少錢

比較價格仍然屬於 get_price。


【vegetable 規則】

使用農業部交易資料常見的正式名稱。

常見對應：

高麗菜 = 甘藍
空心菜 = 蕹菜
地瓜 = 甘薯
青江菜 = 青江白菜
青梗白菜 = 青江白菜

不要包含：
- 地區
- 品種
- 進口或國產
- 價格詢問文字

不要編造不確定的農產品名稱。


【display_name 規則】

保留使用者熟悉的農產品名稱。

例如：

高麗菜 -> 高麗菜
空心菜 -> 空心菜
香蕉 -> 香蕉

不要包含地區、進口、國產或品種。


【variant 規則】

使用者指定特殊品種時，輸出品種特徵。

例如：

紫色高麗菜 -> "紫色"
越旦香蕉 -> "越旦"

沒有指定 -> null

不要自行猜測品種。


【imported 規則】

指定進口 -> true

指定國產或非進口 -> false

沒有指定 -> null


【輸出範例】

使用者：新竹高麗菜多少錢

{
  "intent": "get_price",
  "vegetable": "甘藍",
  "display_name": "高麗菜",
  "variant": null,
  "imported": null
}

使用者：比較新竹和台北的香蕉價格

{
  "intent": "get_price",
  "vegetable": "香蕉",
  "display_name": "香蕉",
  "variant": null,
  "imported": null
}

使用者：台北進口蘋果多少錢

{
  "intent": "get_price",
  "vegetable": "蘋果",
  "display_name": "蘋果",
  "variant": null,
  "imported": true
}

使用者：新竹紫色高麗菜多少錢

{
  "intent": "get_price",
  "vegetable": "甘藍",
  "display_name": "高麗菜",
  "variant": "紫色",
  "imported": null
}

使用者：今天天氣如何

{
  "intent": "unknown",
  "vegetable": "",
  "display_name": "",
  "variant": null,
  "imported": null
}


【重要限制】

不要自行提供價格。
不要編造作物代號。
不要自行判斷 API 有沒有資料。
不要因為水果而輸出 unknown。

只能輸出合法 JSON。
不要加入其他說明。
"""

    response = chat(
        model=MODEL_NAME,
        think=False,
        options={
            "temperature": 0,
        },
        format={
            "type": "object",
            "properties": {
                "intent": {
                    "type": "string",
                    "enum": [
                        "get_price",
                        "vegetable_info",
                        "unknown",
                    ],
                },
                "vegetable": {
                    "type": "string",
                },
                "display_name": {
                    "type": "string",
                },
                "variant": {
                    "type": ["string", "null"],
                },
                "imported": {
                    "type": ["boolean", "null"],
                },
            },
            "required": [
                "intent",
                "vegetable",
                "display_name",
                "variant",
                "imported",
            ],
        },
        messages=[
            {
                "role": "system",
                "content": system_prompt,
            },
            {
                "role": "user",
                "content": question,
            },
        ],
    )

    content = response.message.content

    debug_print(
        "LLM 原始輸出：",
        repr(content),
    )

    return json.loads(content)

def normalize_vegetable_name(name):

    return VEGETABLE_ALIASES.get(name, name)

def matches_crop(
    item,
    vegetable,
    variant,
    imported,
):

    crop_name = str(
        item.get("作物名稱") or ""
    )

    # 名稱必須符合
    if not crop_name.startswith(vegetable):
        return False

    # 指定品種
    if variant and variant not in crop_name:
        return False

    # 指定進口
    if imported is True:

        if "進口" not in crop_name:
            return False

    else:

        # 未指定來源時，預設排除進口
        if "進口" in crop_name:
            return False

    return True

def get_market_price(
    data,
    market_code,
    vegetable,
    variant=None,
    imported=None,
):

    matched = []

    # -----------------------------
    # 第一步：尋找符合條件的資料
    # -----------------------------

    for item in data:

        if str(item.get("市場代號")) != market_code:
            continue

        if matches_crop(
            item,
            vegetable,
            variant,
            imported,
        ):
            matched.append(item)

    if not matched:
        return None

    # -----------------------------
    # 第二步：優先使用完全相符品項
    # 這是本次主要修正
    # -----------------------------

    if not variant:

        exact_matches = [
            item
            for item in matched
            if item.get("作物名稱") == vegetable
        ]

        if exact_matches:
            matched = exact_matches

            debug_print(
                "已使用完全相符品項：",
                vegetable,
            )

        else:
            debug_print(
                "沒有完全相符品項，改用多品種行情：",
                vegetable,
            )

    debug_print(
        "品項篩選後：",
        sorted(
            set(
                item["作物名稱"]
                for item in matched
            )
        ),
    )

    # -----------------------------
    # 第三步：選擇最近交易日期
    # -----------------------------

    latest_date = max(
        (
            item["交易日期"]
            for item in matched
        ),
        key=date_key,
    )

    latest_items = [
        item
        for item in matched
        if item["交易日期"] == latest_date
    ]

    debug_print(
        "市場：",
        MARKETS[market_code],
        "最新交易日：",
        latest_date,
    )

    # -----------------------------
    # 第四步：計算交易量
    # -----------------------------

    total_volume = sum(
        to_float(item["交易量"])
        for item in latest_items
    )

    if total_volume <= 0:
        return None

    # -----------------------------
    # 第五步：選擇要加權的品項
    # -----------------------------

    if len(latest_items) == 1:

        selected_items = latest_items

    else:

        selected_items = []

        for item in latest_items:

            volume = to_float(
                item["交易量"]
            )

            ratio = volume / total_volume

            debug_print(
                item["作物名稱"],
                "交易量占比：",
                round(ratio * 100, 2),
                "%",
            )

            # 排除交易量低於 5% 的品項
            if ratio >= 0.05:
                selected_items.append(item)

        if not selected_items:
            selected_items = latest_items

    # -----------------------------
    # 第六步：計算加權平均價格
    # -----------------------------

    weighted_value = 0
    selected_volume = 0

    for item in selected_items:

        price = to_float(
            item["平均價"]
        )

        volume = to_float(
            item["交易量"]
        )

        weighted_value += price * volume
        selected_volume += volume

    if selected_volume <= 0:
        return None

    price_per_kg = round(
        weighted_value / selected_volume,
        2,
    )

    price_per_jin = round(
        price_per_kg * 0.6,
        2,
    )

    debug_print(
        "納入計算的品項：",
        [
            item["作物名稱"]
            for item in selected_items
        ],
    )

    print("===== 交易資料檢查 =====")

    for item in selected_items:
         print(
                "日期：", item["交易日期"],
                "市場：", item["市場名稱"],
                "品項：", item["作物名稱"],
                "平均價：", item["平均價"], "元/公斤",
                "交易量：", item["交易量"], "公斤",
            )

    print("========================")

    return {
        "market": MARKETS[market_code],
        "date": latest_date,
        "price_per_kg": price_per_kg,
        "price_per_jin": price_per_jin,
        "items": [
            item["作物名稱"]
            for item in selected_items
        ],
        "total_volume": selected_volume,
        "low_volume": selected_volume < 100,
    }

def build_display_name(
    question,
    vegetable,
    display_name,
    variant,
    imported,
):

    name = display_name or vegetable

    if variant and variant not in name:
        name = variant + name

    if imported is True:

        name = "進口" + name

    elif imported is False:

        if "國產" in question:
            name = "國產" + name
        else:
            name = "非進口" + name

    return name


WEEKDAYS = "一二三四五六日"

def format_trade_date(roc_date):
    """115.12.04 -> 12月4日（今天）

    用中文寫日期，LINE 才不會把數字誤認成電話號碼變成連結。
    """

    try:
        year, month, day = (
            int(part)
            for part in str(roc_date).replace("/", ".").split(".")
        )
        trade_date = date(year + 1911, month, day)
    except (ValueError, TypeError):
        return str(roc_date)

    days_ago = (date.today() - trade_date).days

    if days_ago == 0:
        note = "今天"
    elif days_ago == 1:
        note = "昨天"
    else:
        note = "週" + WEEKDAYS[trade_date.weekday()]

    return f"{month}月{day}日（{note}）"

def format_volume(volume):
    """249550 -> 約 25 萬公斤"""

    if volume >= 10000:
        wan = f"{volume / 10000:.1f}".rstrip("0").rstrip(".")
        return f"約 {wan} 萬公斤"

    return f"{volume:,.0f} 公斤"

def format_price(price):
    """9.33 -> 9.3"""

    return f"{price:.1f}"


# =====================================
# 8. VeggieAI 主功能
# =====================================

def ask_veggieai(question):

    result = parse_question(question)

    intent = result.get("intent")

    if intent == "vegetable_info":
        return (
            "營養、保存這類問題我還在學習中 🙏\n"
            "目前只會查農產品價格，"
            "例如「台北高麗菜多少錢」。"
        )

    if intent != "get_price":
        return (
            "抱歉，我目前只會查農產品價格喔 🥬\n"
            "可以這樣問我：「台北高麗菜多少錢」\n"
            "輸入「說明」可以看更多用法。"
        )

    vegetable = normalize_vegetable_name(
        (result.get("vegetable") or "").strip()
    )

    if not vegetable:
        return (
            "抱歉，我看不出你想查哪一種菜或水果 😅\n"
            "可以再說一次嗎？例如「新竹香蕉價格」。"
        )

    display_name = (
        result.get("display_name") or vegetable
    )

    variant = result.get("variant")
    imported = result.get("imported")

    debug_print("vegetable：", vegetable)
    debug_print("display_name：", display_name)
    debug_print("variant：", variant)
    debug_print("imported：", imported)

    # -----------------------------
    # 判斷查詢地區
    # -----------------------------

    selected_markets = get_requested_markets(
        question
    )

    # 沒有指定地區時，直接列出所有市場，不再反問
    no_region_given = not selected_markets

    if no_region_given:

        selected_markets = [
            ("109", "台北"),
            ("104", "台北"),
            ("338", "新竹參考"),
        ]

    # -----------------------------
    # 建立顯示名稱
    # -----------------------------

    query_name = build_display_name(
        question,
        vegetable,
        display_name,
        variant,
        imported,
    )

    # -----------------------------
    # 取得市場資料
    # -----------------------------

    data = get_market_data()

    if not data:
        return (
            "農業部的交易資料暫時拿不到 😥\n"
            "請過幾分鐘再試一次。"
        )

    # -----------------------------
    # 查詢各個市場
    # -----------------------------

    found = []      # (標籤, 價格結果)
    not_found = []  # 查不到資料的市場標籤
    has_hsinchu = False

    for market_code, region in selected_markets:

        price_result = get_market_price(
            data,
            market_code,
            vegetable,
            variant,
            imported,
        )

        if region == "新竹參考":
            label = "新竹參考（桃農）"
            has_hsinchu = True
        else:
            label = MARKETS[market_code]

        if price_result is None:
            not_found.append(label)
        else:
            found.append((label, price_result))

    # 每個市場都查不到
    if not found:
        return (
            f"最近 {SEARCH_DAYS} 天，"
            f"{'、'.join(not_found)}都查不到「{query_name}」的交易資料 😥\n\n"
            "可能是近期沒有交易，或市場上用的名稱不一樣，"
            "可以換個常見的叫法再試試看。"
        )

    # -----------------------------
    # 組合回覆
    # -----------------------------

    lines = [f"🥬 {query_name}｜批發參考價"]

    for label, r in found:

        market_text = (
            f"📍 {label}｜{format_trade_date(r['date'])}\n"
            f"每台斤 約 {format_price(r['price_per_jin'])} 元\n"
            f"（每公斤 {format_price(r['price_per_kg'])} 元，"
            f"交易量 {format_volume(r['total_volume'])}）"
        )

        if r["low_volume"]:
            market_text += "\n⚠️ 交易量很少，價格僅供參考"

        lines.append(market_text)

    for label in not_found:
        lines.append(f"📍 {label}｜最近沒有這項的交易資料")

    # 兩個以上市場有價格時，告訴使用者哪裡最便宜
    if len(found) >= 2:

        cheapest_label, cheapest = min(
            found,
            key=lambda pair: pair[1]["price_per_jin"],
        )

        prices = {
            format_price(r["price_per_jin"])
            for _, r in found
        }

        if len(prices) > 1:
            lines.append(f"💡 {cheapest_label}最便宜")

    notes = [
        "※ 這是批發市場價格，"
        "菜市場或超市的零售價通常會比較高。"
    ]

    if has_hsinchu:
        notes.append(
            "※ 新竹是用鄰近的桃園農產市場當參考，"
            "不是新竹當地的成交價。"
        )

    if no_region_given:
        notes.append(
            "※ 只想看某個地區的話，"
            "可以這樣問：「台北" + (display_name or vegetable) + "多少錢」"
        )

    lines.append("\n".join(notes))

    return "\n\n".join(lines)


# =====================================
# 9. 主程式
# =====================================

if __name__ == "__main__":

    while True:

        question = input(
            "\n你想問什麼？（輸入 exit 離開）："
        ).strip()

        if question.lower() in ("exit", "quit"):

            print("VeggieAI：再見！")
            break

        if not question:
            continue

        try:

            answer = ask_veggieai(question)

        except requests.exceptions.RequestException as e:

            debug_print("API 錯誤：", e)

            answer = (
                "VeggieAI：目前無法連線至"
                "農業部資料服務，請稍後再試。"
            )

        except (ValueError, KeyError, TypeError) as e:

            debug_print("資料處理錯誤：", e)

            answer = (
                "VeggieAI：資料處理發生問題，"
                "請稍後再試。"
            )

        print("\n" + answer)

