import requests
def sniff_chub():
    url = "https://api.chub.ai/api/characters?search=polybuzz&page=1"
    try:
        r = requests.get(url, timeout=5)
        if r.status_code == 200:
            print("SUCCESS_C:chub.ai")
            return True
    except: pass
    return False
sniff_chub()
