import requests
import json
import time

def sniff():
    targets = [
        "https://api.polybuzz.ai/api/v1/home/hotCharacters",
        "https://api.polybuzz.ai/api/v2/character/recommend",
        "https://api.polybuzz.ai/api/v1/explore/recommendList",
        "https://api.polybuzz.ai/api/app/character/list"
    ]
    headers = {
        "User-Agent": "PolyAI/1.0.0 (iPhone; iOS 17.0; Scale/3.00)",
        "accept": "application/json",
        "x-app-version": "1.0.0",
        "x-platform": "ios"
    }
    for url in targets:
        try:
            r = requests.post(url, headers=headers, data={"page": 1, "pageSize": 10}, timeout=5)
            if r.status_code == 200 and 'list' in r.text.lower():
                print(f"SUCCESS_A:{url}")
                return True
        except: pass
    return False

if __name__ == "__main__":
    sniff()
