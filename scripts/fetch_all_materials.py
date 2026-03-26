#!/usr/bin/env python3
"""
fetch_all_materials.py — 顺序批量拉取所有竞品 AppGrowing 素材
"""
import subprocess, os, sys, time

PYTHON = '/Users/cuishijie/.openclaw/workspace/diting/.venv/bin/python3'
SCRIPT = '/Users/cuishijie/.openclaw/workspace/diting/scripts/fetch_ag_materials.py'
OUT_DIR = '/Users/cuishijie/.openclaw/workspace/diting/resources/appgrowing/materials'
COOKIE  = os.environ.get('APPGROWING_COOKIE', '')

if not COOKIE:
    print('❌ 未设置 APPGROWING_COOKIE 环境变量，请先 export APPGROWING_COOKIE="sessionId=..."')
    sys.exit(1)

TARGETS = [
    ('talkie',    '5i5vuUrAa~m8ol1gVl8MgA=='),
    ('joyland',   '19LDb~JHZa~r3SolZxagFg=='),
    ('fantasia',  'QuhQMc3XWODS6D8ZV01Fzw=='),
    ('seaart',    'HJUt7v3qQS0fqDuwneVAvA=='),
    ('privee',    'VGEWE13T17600fo1Bqkg5g=='),
    ('rolechat',  'EUPWh2ahUVa8ZGFEpgpqgQ=='),
    ('crushon',   'wyyyRbv59bquBr3Ck01TEw=='),
]

for comp, brand in TARGETS:
    out_file = os.path.join(OUT_DIR, f'{comp}_materials_all.json')
    if os.path.exists(out_file):
        print(f'⏭  [{comp}] 已存在，跳过')
        continue

    print(f'\n{"="*40}')
    print(f'▶ [{comp}]  brand={brand}')
    print('='*40)
    ret = subprocess.run([
        PYTHON, SCRIPT,
        '--brand', brand,
        '--competitor', comp,
        '--cookie', COOKIE,
        '--max-pages', '30',
        '--delay', '0.8',
    ])
    if ret.returncode == 0:
        print(f'✅ [{comp}] 完成')
    else:
        print(f'❌ [{comp}] 失败，跳过')
    time.sleep(2)

print('\n🎉 全部竞品素材拉取完成！')
