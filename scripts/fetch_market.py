import requests
import json
import os

DATA_DIR = '/Users/cuishijie/.openclaw/workspace/diting/resources/market'
os.makedirs(DATA_DIR, exist_ok=True)
COMPETITORS_PATH = os.path.join(DATA_DIR, 'market_trend.json')

def fetch_market_data():
    url = "https://sim.3ue.co/api/KeywordAnalysis/Pages/Trend?timeGranularity=Weekly&From=2026%7C02%7C14&To=2026%7C03%7C13&keys=ai+roleplay&country=999&Device=Total&Duration=28d&isWindow=true&sourceType=all&latest=28d"
    
    headers = {
        'sec-ch-ua-platform': '"macOS"',
        'Referer': 'https://sim.3ue.co/',
        'sec-ch-ua': '"Not:A-Brand";v="99", "Google Chrome";v="145", "Chromium";v="145"',
        'x-sw-page': 'https://pro.similarweb.com/#/digitalsuite/acquisition/keyword/organic/search/999/28d/trafficAnalysis_2?keyword=ai%20roleplay&mtd=false&webSource=Total&selectedPageTab=Total',
        'sec-ch-ua-mobile': '?0',
        'x-sw-page-view-id': '58572abf-5505-46a8-8572-441fab66fa18',
        'x-requested-with': 'XMLHttpRequest',
        'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/145.0.0.0 Safari/537.36',
        'accept': 'application/json',
        'content-type': 'application/json; charset=utf-8'
    }

    print("[*] 正在从 SimilarWeb 接口采集市场趋势数据...")
    try:
        response = requests.get(url, headers=headers, timeout=15)
        if response.status_code == 200:
            data = response.json()
            with open(COMPETITORS_PATH, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            print(f"[+] 成功！已收录市场趋势数据到: {COMPETITORS_PATH}")
            return True
        else:
            print(f"[-] 采集失败，状态码: {response.status_code}")
            return False
    except Exception as e:
        print(f"[!] 发生异常: {str(e)}")
        return False

if __name__ == "__main__":
    fetch_market_data()
