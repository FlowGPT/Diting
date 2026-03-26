const fs = require('fs');
const { execSync } = require('child_process');
const cheerio = require('cheerio');

const UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36";
const DATA_PATH = '/Users/cuishijie/.openclaw/workspace/diting/resources/polybuzz/full_discovery.json';

async function deepExtractLore(charId) {
    console.log(`[*] 谛听：正在深度解析 Bot [${charId}] 的神魂 (Lore)...`);
    const url = `https://www.polybuzz.ai/chat/${charId}`;
    
    try {
        const cmd = `curl -s -L -H "User-Agent: ${UA}" -H "Referer: https://www.polybuzz.ai/discover" "${url}"`;
        const html = execSync(cmd).toString();
        const $ = cheerio.load(html);

        // 针对 Polybuzz 详情页 SSR 结构的解析规律
        // 这里的选择器需根据其实际渲染架构动态调整 (基于常见人设页特征)
        const lore = $('div[class*="desc"], div[class*="content"], p[class*="description"]').text().trim();
        const greeting = $('div[class*="greeting"], div[class*="first_msg"]').text().trim();
        
        // 提取背景 JSON (Nuxt 3 payload 模式)
        let rawData = null;
        const scriptMatch = html.match(/<script type="application\/json" data-nuxt-data="nuxt-app"[^>]*>(.*?)<\/script>/);
        if (scriptMatch) {
            try {
                rawData = JSON.parse(scriptMatch[1]);
            } catch(e) {}
        }

        return {
            charId,
            lore: lore || "未公开背景",
            greeting: greeting || "无开场白",
            extractedAt: new Date().toISOString()
        };
    } catch (e) {
        return { charId, error: e.message };
    }
}

async function runFurryDeepDive() {
    if (!fs.existsSync(DATA_PATH)) {
        console.log("[-] 数据库不存在，请先运行列表抓取。");
        return;
    }

    const db = JSON.parse(fs.readFileSync(DATA_PATH, 'utf-8'));
    const furryBots = db.filter(b => b.source === 'Furry' || (b.tags && b.tags.includes('Furry'))).slice(0, 5);

    if (furryBots.length === 0) {
        console.log("[-] 尚未同步到 Furry 分类的 Bot，请刷新看板确认列表进度。");
        return;
    }

    console.log(`[🚀] 谛听：发现 ${furryBots.length} 个 Furry 目标，开始性格拆解...`);
    
    for (const bot of furryBots) {
        const details = await deepExtractLore(bot.charId);
        // 更新数据库记录（编辑权限）
        const currentDb = JSON.parse(fs.readFileSync(DATA_PATH, 'utf-8'));
        const index = currentDb.findIndex(b => b.charId === bot.charId);
        if (index !== -1) {
            currentDb[index] = { ...currentDb[index], ...details };
            fs.writeFileSync(DATA_PATH, JSON.stringify(currentDb, null, 2));
            console.log(`[✔] 已解析: ${bot.name} 的人设背景。`);
        }
        await new Promise(r => setTimeout(r, 3000)); // 礼貌延迟
    }
    console.log("[✔] Furry 分类深度调研完成，数据已同步至后台详情。");
}

runFurryDeepDive();
