#!/usr/bin/env python3
"""
fetch_ag_materials.py — 通过 AppGrowing GraphQL API 批量拉取竞品素材
用法: python3 fetch_ag_materials.py --brand <appBrandId> --competitor <name> --cookie <sessionId>

示例:
  python3 fetch_ag_materials.py \
    --brand Q5wmKbX4NEOTByjVfOam7g== \
    --competitor character_ai \
    --cookie "sessionId=eyJ..."
"""
import json, time, argparse, os, urllib.request, urllib.parse

OUT_DIR = '/Users/cuishijie/.openclaw/workspace/diting/resources/appgrowing/materials'
GRAPHQL_URL = 'https://api-appgrowing-global.youcloud.com/graphql'

QUERY = """
 query appMaterialList (
  $purpose: Int!
  $isAllDate: Int
  $field: String
  $order: MaterialListSort!
  $page: Int
  $appBrand: String
  $accurateSearch: Int
 ) {
  materialList (
   purpose: $purpose
   isAllDate: $isAllDate
   field: $field
   order: $order
   page: $page
   appBrand: $appBrand
   accurateSearch: $accurateSearch
  ) {
   page total limit
   data {
    material {
     id type startDate endDate duration impression_inc_2y similar_cnt
     creative { slogan resource { width height format path poster duration } }
     area { cc name }
     media { id name }
     resourceElement { name }
    }
   }
  }
 }
"""

def fetch_page(brand_id, page, cookie):
    payload = json.dumps({
        "operationName": "appMaterialList",
        "query": QUERY,
        "variables": {
            "purpose": 2,
            "isAllDate": 1,
            "order": "max_dt_desc",
            "page": page,
            "field": "all",
            "accurateSearch": 1,
            "appBrand": brand_id
        }
    }).encode()

    req = urllib.request.Request(GRAPHQL_URL, data=payload, method='POST', headers={
        'content-type': 'application/json',
        'accept-language': 'zh',
        'origin': 'https://appgrowing-global.youcloud.com',
        'cookie': cookie,
        'user-agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/145.0.0.0 Safari/537.36',
    })
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read())

def parse_item(mat):
    cr = mat.get('creative') or {}
    res = (cr.get('resource') or [{}])[0]
    return {
        'id': mat.get('id'),
        'type': mat.get('type'),
        'startDate': mat.get('startDate'),
        'endDate': mat.get('endDate'),
        'duration': mat.get('duration') or res.get('duration'),
        'slogan': cr.get('slogan') or '',
        'media_url': res.get('path') or '',
        'cover': res.get('poster') or '',
        'width': res.get('width'),
        'height': res.get('height'),
        'format': res.get('format'),
        'exposure': mat.get('impression_inc_2y') or '',
        'similar_cnt': mat.get('similar_cnt'),
        'tags': [t.get('name') for t in (mat.get('resourceElement') or [])],
        'media': [m.get('name') for m in (mat.get('media') or [])],
        'area': [a.get('cc') for a in (mat.get('area') or [])],
    }

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--brand', required=True, help='AppGrowing appBrand ID')
    parser.add_argument('--competitor', required=True, help='竞品名，用作文件名')
    parser.add_argument('--cookie', required=True, help='完整 cookie 字符串，至少含 sessionId=...')
    parser.add_argument('--max-pages', type=int, default=30, help='最多抓多少页（每页50条），默认30页=1500条')
    parser.add_argument('--delay', type=float, default=1.0, help='每页间隔秒数')
    args = parser.parse_args()

    os.makedirs(OUT_DIR, exist_ok=True)
    all_items = []
    total = None

    page = 1
    while page <= args.max_pages:
        print(f'[p{page}] 拉取中...', flush=True)
        try:
            data = fetch_page(args.brand, page, args.cookie)
            ml = data.get('data', {}).get('materialList', {})
            items = [parse_item(d['material']) for d in ml.get('data', []) if d.get('material')]
            if total is None:
                total = ml.get('total', 0)
                print(f'     总计 {total} 条素材，limit={ml.get("limit",50)}', flush=True)
            if not items:
                print(f'     第{page}页无数据，结束', flush=True)
                break
            all_items.extend(items)
            print(f'     +{len(items)} 条，累计 {len(all_items)}/{total}', flush=True)
            if len(all_items) >= total:
                break
            page += 1
            time.sleep(args.delay)
        except Exception as e:
            print(f'     [ERROR] p{page}: {e}', flush=True)
            break

    out_path = os.path.join(OUT_DIR, f'{args.competitor}_materials_all.json')
    out = {
        'competitor': args.competitor,
        'source': 'AppGrowing Global - GraphQL API',
        'fetchedAt': time.strftime('%Y-%m-%d'),
        'total_count': total,
        'fetched_count': len(all_items),
        'data': all_items,
    }
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(f'\n✅ 完成！共 {len(all_items)} 条，已保存至 {out_path}', flush=True)

if __name__ == '__main__':
    main()
