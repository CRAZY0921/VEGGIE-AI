import requests

url = "https://data.moa.gov.tw/Service/OpenData/FromM/FarmTransData.aspx"

params = {
    "StartDate": "115.10.07",
    "EndDate": "115.10.07"
}

response = requests.get(url, params=params, timeout=30)
response.raise_for_status()

data = response.json()

print("資料筆數：", len(data))
print("前五筆作物：", [
    item.get("作物名稱") for item in data[:5]
])

dates = sorted(set(
    item["交易日期"]
    for item in data
))

print("資料包含的交易日期：", dates)