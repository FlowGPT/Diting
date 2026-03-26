#!/bin/bash
# fetch_all_materials.sh — 批量拉取所有竞品 AppGrowing 素材
# 用法: bash fetch_all_materials.sh

PYTHON="/Users/cuishijie/.openclaw/workspace/diting/.venv/bin/python3"
SCRIPT="/Users/cuishijie/.openclaw/workspace/diting/scripts/fetch_ag_materials.py"
COOKIE="${APPGROWING_COOKIE:?'❌ 未设置 APPGROWING_COOKIE 环境变量，请先 export APPGROWING_COOKIE=\"sessionId=...\"'}"

declare -A BRANDS
BRANDS["talkie"]="5i5vuUrAa~m8ol1gVl8MgA=="
BRANDS["joyland"]="19LDb~JHZa~r3SolZxagFg=="
BRANDS["fantasia"]="QuhQMc3XWODS6D8ZV01Fzw=="
BRANDS["seaart"]="HJUt7v3qQS0fqDuwneVAvA=="
BRANDS["privee"]="VGEWE13T17600fo1Bqkg5g=="
BRANDS["rolechat"]="EUPWh2ahUVa8ZGFEpgpqgQ=="
BRANDS["crushon"]="wyyyRbv59bquBr3Ck01TEw=="

ORDER="talkie joyland fantasia seaart privee rolechat crushon"

for comp in $ORDER; do
    brand="${BRANDS[$comp]}"
    out_file="/Users/cuishijie/.openclaw/workspace/diting/resources/appgrowing/materials/${comp}_materials_all.json"

    if [ -f "$out_file" ]; then
        echo "⏭ [$comp] 已存在，跳过"
        continue
    fi

    echo ""
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    echo "▶ [$comp] brand=$brand"
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    $PYTHON $SCRIPT \
        --brand "$brand" \
        --competitor "$comp" \
        --cookie "$COOKIE" \
        --max-pages 30 \
        --delay 0.8
    echo "✅ [$comp] 完成"
    sleep 2
done

echo ""
echo "🎉 全部竞品素材拉取完成！"
