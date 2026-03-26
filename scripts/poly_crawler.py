import requests
import json
import os
import sys

# 一次性读取配置
def get_config():
    config = {}
    with open('/Users/cuishijie/.openclaw/workspace/diting/scripts/.env.polybuzz', 'r') as f:
        for line in f:
            if '=' in line:
                k, v = line.strip().split('=', 1)
                config[k] = v.strip('"')
    return config

def fetch_characters(page=1, page_size=20):
    config = get_config()
    # 核心猜测：尝试多个可能的列表接口
    # 路径 1: 首页推荐 (基于 Nuxt 常见命名)
    # 路径 2: 根据之前对话推测的 list 接口
    urls = [
        "https://api.polybuzz.ai/api/v1/home/recommend",
        "https://api.polybuzz.ai/api/v1/character/recommend",
        "https://api.polybuzz.ai/api/v1/character/all",
        "https://api.polybuzz.ai/api/v1/explore/list"
    ]
    
    headers = {
        'host': 'api.polybuzz.ai',
        'accept': 'application/json, text/plain, */*',
        'accept-language': 'zh-CN,zh;q=0.9,en;q=0.8',
        'content-type': 'application/x-www-form-urlencoded',
        'cuid': config['POLY_CUID'],
        'origin': 'https://www.polybuzz.ai',
        'referer': 'https://www.polybuzz.ai/discover',
        'user-agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36',
        'x-languageid': '5',
        'x-localtimezone': 'Asia/Shanghai'
    }
    
    cookies = {
        'session': config['POLY_SESSION'],
        'poly_cuid': config['POLY_CUID'],
        'polyai-locale': 'en',
        'polyai-locale-key': '5'
    }

    for url in urls:
        print(f"[*] 正在尝试接口: {url}")
        try:
            # 尝试不同参数名: page/pageSize, offset/limit
            payload = {'page': page, 'pageSize': 20}
            response = requests.post(url, headers=headers, cookies=cookies, data=payload, timeout=5)
            
            if response.status_code == 200:
                data = response.json()
                if data.get('errNo') == 0:
                    characters = data.get('data', {}).get('list', [])
                    if characters:
                        print(f"[+] 成功！在 {url} 抓取到 {len(characters)} 个 Bot")
                        return characters
            print(f"[-] {url} 返回状态码: {response.status_code}")
        except Exception as e:
            print(f"[-] {url} 请求异常")
    
    print(f"[*] 正在尝试抓取 Polybuzz 推荐列表 (页码: {page})...")
    try:
        response = requests.post(url, headers=headers, cookies=cookies, data=payload, timeout=10)
        if response.status_code == 200:
            data = response.json()
            if data.get('errNo') == 0:
                characters = data.get('data', {}).get('list', [])
                print(f"[+] 成功抓取到 {len(characters)} 个 Bot 信息")
                return characters
            else:
                print(f"[-] API 报错: {data.get('errstr')}")
        else:
            print(f"[-] 请求失败，状态码: {response.status_code}")
            # 如果接口路径不对，尝试替代路径
            if response.status_code == 404:
                print("[!] 尝试备选路径 api/v1/v2/home/list ...")
                # 这里可以扩展其他探测路径
    except Exception as e:
        print(f"[!] 发生异常: {str(e)}")
    return []

def main():
    characters = fetch_characters(page=1, page_size=50)
    if characters:
        save_path = '/Users/cuishijie/.openclaw/workspace/diting/resources/polybuzz/characters_latest.json'
        with open(save_path, 'w', encoding='utf-8') as f:
            json.dump(characters, f, ensure_ascii=False, indent=2)
        print(f"[✔] 原始数据已保存至: {save_path}")
        
        # 简单输出前几个 Bot 名称作为预览
        for bot in characters[:5]:
            print(f" - [{bot.get('charId')}] {bot.get('name')}: {bot.get('subtitle')[:30]}...")
    else:
        print("[!] 未能获取到任何数据，请检查 Session 是否过期或接口路径。")

if __name__ == "__main__":
    main()
