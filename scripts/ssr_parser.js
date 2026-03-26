const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const DATA_PATH = '/Users/cuishijie/.openclaw/workspace/diting/resources/polybuzz/full_discovery.json';
const PROGRESS_PATH = '/Users/cuishijie/.openclaw/workspace/diting/resources/polybuzz/crawl_progress.json';

const categories = [
    { name: 'Recommend', path: '/discover' },
    { name: 'Webtoon', path: '/discover?tag=Webtoon' },
    { name: 'Anime', path: '/discover?tag=Anime' },
    { name: 'Dominant', path: '/discover?tag=Dominant' },
    { name: 'OC', path: '/discover?tag=OC' },
    { name: 'Mafia', path: '/discover?tag=Mafia' },
    { name: 'Yandere', path: '/discover?tag=Yandere' },
    { name: 'Furry', path: '/discover?tag=Furry' },
    { name: 'Femboy', path: '/discover?tag=Femboy' },
    { name: 'Horror', path: '/discover?tag=Horror' },
    { name: 'Celebrity', path: '/discover?tag=Celebrity' },
    { name: 'Harem', path: '/discover?tag=Harem' },
    { name: 'Fantasy', path: '/discover?tag=Fantasy' },
    { name: 'Secret Crush', path: '/discover?tag=Secret%20Crush' },
    { name: 'Game', path: '/discover?tag=Game' },
    { name: 'Movies&TV', path: '/discover?tag=Movies%26TV' },
    { name: 'Text Game', path: '/discover?tag=Text%20Game' },
    { name: 'RPG', path: '/discover?tag=RPG' },
    { name: 'Werewolf', path: '/discover?tag=Werewolf' },
    { name: 'Betray&Revenge', path: '/discover?tag=Betray%26Revenge' },
    { name: 'Adventure', path: '/discover?tag=Adventure' },
    { name: 'Paranormal', path: '/discover?tag=Paranormal' },
    { name: 'Sci-Fi', path: '/discover?tag=Sci-Fi' },
    { name: 'BL', path: '/discover?tag=BL' },
    { name: 'GL', path: '/discover?tag=GL' }
];

function updateProgress(data) {
    fs.writeFileSync(PROGRESS_PATH, JSON.stringify({ ...data, updatedAt: new Date().toISOString() }, null, 2));
}

function saveData(newBots) {
    let existing = [];
    if (fs.existsSync(DATA_PATH)) {
        try { existing = JSON.parse(fs.readFileSync(DATA_PATH, 'utf-8')); } catch(e) {}
    }
    const botMap = new Map();
    existing.forEach(b => { if(b.charId) botMap.set(b.charId, b); });
    newBots.forEach(b => {
        if (!b.charId) return;
        if (botMap.has(b.charId)) {
            botMap.set(b.charId, { ...botMap.get(b.charId), ...b });
        } else {
            botMap.set(b.charId, b);
        }
    });
    const result = Array.from(botMap.values());
    const tempPath = DATA_PATH + '.tmp';
    fs.writeFileSync(tempPath, JSON.stringify(result, null, 2));
    fs.renameSync(tempPath, DATA_PATH);
    return result.length;
}

(async () => {
    console.log("🚀 WebMCP 深度抓取引擎启动 (Infinite Scroll 模式)...");
    const browser = await chromium.launch({ headless: true });
    const context = await browser.newContext({
        userAgent: 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36'
    });
    const page = await context.newPage();

    let completed = 0;
    for (const cat of categories) {
        const url = `https://www.polybuzz.ai${cat.path}`;
        updateProgress({ currentTask: `正在深度抓取: ${cat.name}`, totalCategories: categories.length, completedCategories: completed });
        console.log(`[*] 进入分类: ${cat.name} -> ${url}`);
        
        try {
            await page.goto(url, { waitUntil: 'networkidle', timeout: 60000 });
            
            // 模拟 5 次深度滚动，触发 5 屏懒加载
            for (let i = 0; i < 5; i++) {
                await page.evaluate(() => window.scrollBy(0, 2000));
                await page.waitForTimeout(2000);
            }

            const bots = await page.evaluate((sourceLabel) => {
                const results = [];
                document.querySelectorAll('a[href*="/chat/"]').forEach(el => {
                    const href = el.getAttribute('href');
                    const charId = href.split('/').pop().split('?')[0];
                    const name = el.querySelector('h2, h3, div')?.innerText || "";
                    const subtitle = el.querySelector('p')?.innerText || "";
                    const img = el.querySelector('img');
                    const avatar = img?.getAttribute('data-src') || img?.src || "";
                    const tags = Array.from(el.querySelectorAll('span')).map(s => s.innerText.trim()).filter(t => t.length > 0 && t.length < 15);
                    
                    if (charId && name.length > 0 && isNaN(name.charAt(0))) {
                        results.push({ charId, name, subtitle, avatar, tags, source: sourceLabel, url: "https://www.polybuzz.ai" + href });
                    }
                });
                return results;
            }, cat.name);

            const total = saveData(bots);
            completed++;
            console.log(`[+] 分类 ${cat.name} 深度扫描完成，新增/更新了 ${bots.length} 个 Bot`);
            updateProgress({ currentTask: `已完成: ${cat.name}`, totalCategories: categories.length, completedCategories: completed, totalBots: total });
        } catch (e) {
            console.error(`[-] 分类 ${cat.name} 扫描失败: ${e.message}`);
        }
    }

    await browser.close();
    console.log(`✔ 深度抓取任务全部结束。最终收录 ${saveData([])} 个 Bot。`);
})();
