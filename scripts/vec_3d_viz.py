#!/usr/bin/env python3
"""
vec_3d_viz.py — 角色宇宙三维语义可视化（Embedding 轴投影版）

方法：
  不用手工打分，而是从向量库中找各端极典型 bot，
  取其 embedding 均值差作为轴方向，投影全量 bot。
  结果是自然连续分布，无离散堆叠。

三轴语义：
  X: 幻想←→现实  (Fantasy/RPG/Supernatural vs Slice-of-life/School/Drama)
  Y: 非人←→人类  (Furry/Monster/Demon vs Human/Student/Realistic)
  Z: 黑暗←→温情  (Horror/Villain/Dark vs Romance/Gentle/Wholesome)
"""

import argparse, os, sys
import numpy as np

VECDB_PATH = '/Users/cuishijie/.openclaw/workspace/diting/resources/vector_db'
OUT_DIR    = '/Users/cuishijie/.openclaw/workspace/diting/resources/viz'
COLLECTION = 'bots'

COMP_COLORS = {
    'polybuzz':    '#7673ff',
    'emochi':      '#ff6b9d',
    'joyland':     '#00d4aa',
    'talkie':      '#ff9f43',
    'privee':      '#a29bfe',
    'spicychat':   '#fd79a8',
    'crushon':     '#e17055',
    'rolechar':    '#54a0ff',
    'characterai': '#00cec9',
    'seaart':      '#ffeaa7',
    'unknown':     '#888888',
}

# 各轴的锚点 tag（越极端越好）
AXES = {
    'X_fantasy_low': {'fantasy','rpg','isekai','supernatural','werewolf','vampire',
                      'demon','witch','mage','dragon','elf','fairy','ghost',
                      'paranormal','magic','medieval','omegaverse'},
    'X_real_high':   {'slice of life','school','office','drama','modern','realistic',
                      'contemporary','sports','celebrity','daily life','college'},
    'Y_nonhuman_low':{'furry','animal','dragon','monster','beast','feral','mermaid',
                      'centaur','demon','android','robot','alien','neko','anthro',
                      'werewolf','vampire','elf','angel','spirit','ghost','zombie'},
    'Y_human_high':  {'human','realistic','student','school','office','sports',
                      'celebrity','family','teacher','doctor','warrior','soldier',
                      'mafia','boss','romance','drama'},
    'Z_dark_low':    {'horror','villain','dark','evil','yandere','manipulative',
                      'possessive','sadistic','cruel','cold','ruthless','murderer',
                      'killer','assassin','toxic','dominant','bully','enemy',
                      'revenge','tragedy','angst','dystopia','apocalypse'},
    'Z_warm_high':   {'romance','gentle','loyal','protective','wholesome','caring',
                      'sweet','kind','warm','love','fluff','soft','friendly',
                      'cute','kawaii','family','comfort','healing','cozy',
                      'cheerful','happy','supportive','tender','affectionate'},
}

MIN_ANCHOR = 30  # 每端至少需要多少个 bot 作为锚点


def get_anchor_mask(tags_list, tag_set, threshold=1):
    """返回 tags 命中 tag_set 至少 threshold 个的 bot index"""
    mask = []
    for i, t in enumerate(tags_list):
        tags = {x.strip().lower() for x in (t or '').split(',') if x.strip()}
        if len(tags & tag_set) >= threshold:
            mask.append(i)
    return np.array(mask, dtype=int)


def project_axis(embeddings, low_idx, high_idx):
    """
    用两端锚点均值差向量作为语义轴，
    将所有 embedding 投影到 [0,1]
    """
    low_center  = embeddings[low_idx].mean(axis=0)
    high_center = embeddings[high_idx].mean(axis=0)
    axis_vec    = high_center - low_center
    norm        = np.linalg.norm(axis_vec)
    if norm < 1e-8:
        return np.full(len(embeddings), 0.5)
    axis_unit = axis_vec / norm
    # 投影：dot product with axis direction
    proj = embeddings @ axis_unit
    # 归一化到 [0,1]，以锚点为参考
    ref_low  = proj[low_idx].mean()
    ref_high = proj[high_idx].mean()
    if ref_high <= ref_low:
        return np.full(len(embeddings), 0.5)
    normalized = (proj - ref_low) / (ref_high - ref_low)
    return np.clip(normalized, 0, 1)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out',    default=None)
    parser.add_argument('--sample', type=int, default=0)
    args = parser.parse_args()

    out_path = args.out or os.path.join(OUT_DIR, '3d_map.html')
    os.makedirs(os.path.dirname(out_path), exist_ok=True)

    # ── 1. 读向量库 ───────────────────────────────────────────────
    print('[1/4] 读取向量库...')
    import chromadb
    client = chromadb.PersistentClient(VECDB_PATH)
    col    = client.get_collection(COLLECTION)
    total  = col.count()
    limit  = args.sample if args.sample > 0 else total

    # ChromaDB 单次 get 最多返回 ~1000 条，需分页拉取
    all_embeddings = []
    all_metas = []
    BATCH = 1000
    offset = 0
    while offset < limit:
        batch_limit = min(BATCH, limit - offset)
        r = col.get(limit=batch_limit, offset=offset, include=['embeddings', 'metadatas'])
        if r['embeddings'] is None or len(r['embeddings']) == 0:
            break
        all_embeddings.extend(r['embeddings'])
        all_metas.extend(r['metadatas'])
        offset += len(r['embeddings'])

    embeddings = np.array(all_embeddings, dtype=np.float32)
    metas      = all_metas
    print(f'     加载: {len(metas)} 条，维度: {embeddings.shape[1]}')

    names       = [m.get('name', '?')            for m in metas]
    competitors = [m.get('competitor', 'unknown') for m in metas]
    tags_list   = [m.get('tags', '')              for m in metas]
    chat_counts = [int(m.get('chatCount', 0) or 0) for m in metas]
    main_tags   = [t.split(',')[0].strip() if t else 'unknown' for t in tags_list]

    # L2归一化（cosine 空间里方向更重要）
    norms = np.linalg.norm(embeddings, axis=1, keepdims=True)
    norms[norms < 1e-8] = 1
    embeddings = embeddings / norms

    # ── 2. 语义轴投影 ─────────────────────────────────────────────
    print('[2/4] 计算语义轴锚点并投影...')

    def axis_proj(low_key, high_key):
        low_idx  = get_anchor_mask(tags_list, AXES[low_key])
        high_idx = get_anchor_mask(tags_list, AXES[high_key])
        print(f'     {low_key}: {len(low_idx)} 锚点 | {high_key}: {len(high_idx)} 锚点')
        if len(low_idx) < MIN_ANCHOR or len(high_idx) < MIN_ANCHOR:
            print(f'     ⚠️  锚点不足，使用随机投影')
            return np.random.uniform(0.2, 0.8, len(metas))
        return project_axis(embeddings, low_idx, high_idx)

    x_coords = axis_proj('X_fantasy_low', 'X_real_high')
    y_coords = axis_proj('Y_nonhuman_low', 'Y_human_high')
    z_coords = axis_proj('Z_dark_low',     'Z_warm_high')

    coords = np.stack([x_coords, y_coords, z_coords], axis=1)

    for i, label in enumerate(['幻想↔现实 X', '非人↔人类 Y', '黑暗↔温情 Z']):
        c = coords[:, i]
        print(f'     {label}: min={c.min():.2f} max={c.max():.2f} mean={c.mean():.2f} std={c.std():.2f}')

    # ── 3. 颜色 = 竞品色 ─────────────────────────────────────────
    print('[3/4] 计算颜色...')
    colors = [COMP_COLORS.get(c, '#888888') for c in competitors]

    chat_arr = np.array(chat_counts, dtype=float)
    def norm01(a):
        mn, mx = a.min(), a.max()
        return (a - mn) / (mx - mn) if mx > mn else np.zeros_like(a)
    sizes = 3 + norm01(np.log1p(chat_arr)) * 10

    # ── 4. Plotly ─────────────────────────────────────────────────
    print('[4/4] 生成 Plotly HTML...')
    try:
        import plotly.graph_objects as go
    except ImportError:
        import subprocess
        subprocess.run([sys.executable, '-m', 'pip', 'install', 'plotly', '-q'])
        import plotly.graph_objects as go

    hover = [
        f'<b>{n}</b><br>'
        f'竞品: {c}<br>Tag: {t}<br>💬 {chat:,}<br>'
        f'幻想↔现实: {x:.2f} · 非人↔人类: {y:.2f} · 黑暗↔温情: {z:.2f}'
        for n, c, t, chat, x, y, z in zip(
            names, competitors, main_tags, chat_counts,
            x_coords, y_coords, z_coords
        )
    ]

    from collections import defaultdict
    comp_indices = defaultdict(list)
    for i, c in enumerate(competitors):
        comp_indices[c].append(i)

    traces = []
    for comp, idxs in sorted(comp_indices.items(), key=lambda x: -len(x[1])):
        idxs  = np.array(idxs)
        color = COMP_COLORS.get(comp, '#888888')
        traces.append(go.Scatter3d(
            x=coords[idxs, 0],
            y=coords[idxs, 1],
            z=coords[idxs, 2],
            mode='markers',
            name=f'{comp} ({len(idxs)})',
            marker=dict(
                size=sizes[idxs].tolist(),
                color=color,
                opacity=0.78,
                line=dict(width=0),
            ),
            text=[hover[i] for i in idxs],
            hovertemplate='%{text}<extra></extra>',
        ))

    fig = go.Figure(data=traces)

    fig.add_annotation(
        text=(
            '<b style="color:#ccc;font-size:12px;">坐标轴含义</b><br>'
            '<span style="color:#888;font-size:11px;">'
            '<b style="color:#aaa;">X</b> 幻想 ←—— ——→ 现实<br>'
            '<b style="color:#aaa;">Y</b> 非人 ←—— ——→ 人类<br>'
            '<b style="color:#aaa;">Z</b> 黑暗 ←—— ——→ 温情<br>'
            '点大小 = 对话热度<br>'
            '颜色 = 竞品来源<br>'
            '<span style="color:#555;font-size:10px;">基于 Embedding 语义轴投影</span>'
            '</span>'
        ),
        xref='paper', yref='paper',
        x=0.01, y=0.01,
        showarrow=False, align='left',
        bgcolor='rgba(31,34,51,0.92)',
        bordercolor='rgba(255,255,255,0.08)',
        borderwidth=1, borderpad=10,
        font=dict(size=11, color='#888'),
    )

    fig.update_layout(
        paper_bgcolor='#1f2233',
        plot_bgcolor='#1f2233',
        title=None,
        legend=dict(
            bgcolor='rgba(31,34,51,0.90)',
            bordercolor='rgba(255,255,255,0.08)',
            borderwidth=1,
            font=dict(color='#ccc', size=11),
            itemsizing='constant',
        ),
        scene=dict(
            bgcolor='rgba(0,0,0,0)',
            xaxis=dict(
                title=dict(text='幻想 ←→ 现实', font=dict(color='#888', size=11)),
                showgrid=True, gridcolor='rgba(255,255,255,0.10)',
                backgroundcolor='rgba(0,0,0,0)',
                zeroline=False, showline=False,
                tickfont=dict(color='#666', size=9),
                range=[0, 1],
            ),
            yaxis=dict(
                title=dict(text='非人 ←→ 人类', font=dict(color='#888', size=11)),
                showgrid=True, gridcolor='rgba(255,255,255,0.10)',
                backgroundcolor='rgba(0,0,0,0)',
                zeroline=False, showline=False,
                tickfont=dict(color='#666', size=9),
                range=[0, 1],
            ),
            zaxis=dict(
                title=dict(text='黑暗 ←→ 温情', font=dict(color='#888', size=11)),
                showgrid=True, gridcolor='rgba(255,255,255,0.10)',
                backgroundcolor='rgba(0,0,0,0)',
                zeroline=False, showline=False,
                tickfont=dict(color='#666', size=9),
                range=[0, 1],
            ),
            camera=dict(eye=dict(x=1.9, y=1.9, z=1.1)),
        ),
        margin=dict(l=0, r=0, t=48, b=0),
        hoverlabel=dict(
            bgcolor='#1e2235',
            bordercolor='#7673ff',
            font=dict(color='#e0e0e0', size=12),
        ),
    )

    html = fig.to_html(
        full_html=True, include_plotlyjs='cdn',
        config={'displayModeBar': False, 'displaylogo': False},
    )
    html = html.replace('<body>', '<body style="margin:0;padding:0;background:#1f2233;">')

    # 注入左右缓慢晃动动画
    sway_js = """
<script>
(function() {
    var gd = null;
    var paused = false;
    var pauseTimer = null;
    var t = 0;
    var BASE_X = 1.9, BASE_Y = 1.9, BASE_Z = 1.1;
    var BASE_ANGLE = Math.atan2(BASE_Y, BASE_X);
    var BASE_R = Math.sqrt(BASE_X * BASE_X + BASE_Y * BASE_Y);
    var SWING_DEG = 15 * Math.PI / 180;

    function getPlotDiv() {
        return document.querySelector('.plotly-graph-div') || document.querySelector('[id^="plotly-"]');
    }

    function sway() {
        if (!gd || paused) { requestAnimationFrame(sway); return; }
        t += 0.0008;
        var angle = BASE_ANGLE + Math.sin(t) * SWING_DEG;
        Plotly.relayout(gd, {'scene.camera.eye': {
            x: BASE_R * Math.cos(angle),
            y: BASE_R * Math.sin(angle),
            z: BASE_Z
        }}).catch(function(){});
        requestAnimationFrame(sway);
    }

    function init() {
        gd = getPlotDiv();
        if (!gd) { setTimeout(init, 500); return; }
        // 监听 DOM 鼠标/触摸事件
        gd.addEventListener('mousedown', function() {
            paused = true; clearTimeout(pauseTimer);
        });
        gd.addEventListener('mouseup', function() {
            clearTimeout(pauseTimer);
            pauseTimer = setTimeout(function() { paused = false; }, 2000);
        });
        gd.addEventListener('mouseleave', function() {
            clearTimeout(pauseTimer);
            pauseTimer = setTimeout(function() { paused = false; }, 2000);
        });
        gd.addEventListener('touchstart', function() {
            paused = true; clearTimeout(pauseTimer);
        }, {passive:true});
        gd.addEventListener('touchend', function() {
            clearTimeout(pauseTimer);
            pauseTimer = setTimeout(function() { paused = false; }, 2000);
        });
        requestAnimationFrame(sway);
    }

    if (window.Plotly) { setTimeout(init, 1000); }
    else { window.addEventListener('load', function() { setTimeout(init, 1000); }); }
})();
</script>"""

    html = html.replace('</body>', sway_js + '\n</body>')

    with open(out_path, 'w', encoding='utf-8') as f:
        f.write(html)

    print(f'\n✅ 已生成: {out_path}')
    print(f'   点数: {len(metas)} | 大小: {os.path.getsize(out_path)//1024} KB')


if __name__ == '__main__':
    main()
