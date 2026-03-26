const { chromium } = require('playwright');
const fs = require('fs');

const DATA_PATH = '/Users/cuishijie/.openclaw/workspace/diting/resources/polybuzz/full_discovery.json';

(async () => {
    console.log("🚀 启动 Playwright 权限模式同步...");
    const browser = await chromium.launch({ headless: true });
    // 注入和你之前浏览器一致的 UA，模拟真实用户
    const context = await browser.newContext({
        userAgent: 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36'
    });
    const page = await context.newPage();

    let db = JSON.parse(fs.readFileSync(DATA_PATH, 'utf-8'));
    // 找一个有 URL 但没 Greeting 的样本：Dallas Winston
    const target = db.find(b => b.name && b.name.includes('Dallas') && !b.greeting);
    
    if (!target) {
        console.log("[-] 没找到目标样本");
        await browser.close();
        return;
    }

    console.log(`[*] 正在尝试突破验证访问: ${target.name} (${target.url})`);
    try {
        await page.goto(target.url, { waitUntil: 'networkidle', timeout: 60000 });
        
        // 尝试从 Nuxt 数据岛提取
        const greeting = await page.evaluate(() => {
            const dataScript = document.querySelector('#__NUXT_DATA__');
            if (dataScript) {
                const raw = JSON.parse(dataScript.textContent);
                // 搜索 speechText 标记
                const speechIdx = raw.findIndex(v => v && typeof v === 'object' && 'speechText' in v);
                if (speechIdx !== -1) {
                    const textIdx = raw[speechIdx].speechText;
                    return raw[textIdx];
                }
            }
            // Fallback: 找第一个长的 p 标签
            const p = Array.from(document.querySelectorAll('p')).find(el => el.innerText.length > 30);
            return p ? p.innerText : null;
        });

        if (greeting) {
            console.log(`[+] 成功俘获 Zoro 同伴 [${target.name}] 的开场白: ${greeting.substring(0, 50)}...`);
            target.greeting = greeting;
            fs.writeFileSync(DATA_PATH, JSON.stringify(db, null, 2));
            console.log("[✔] 数据库已更新");
        } else {
            console.log("[-] 还是没抓到，可能触发了 Cloudflare 阻断。");
            // 截图存证，看看是不是验证码
            await page.screenshot({ path: '/Users/cuishijie/.openclaw/workspace/diting/scripts/verify_fail.png' });
        }
    } catch (e) {
        console.error("[-] 执行异常:", e.message);
    }

    await browser.close();
})();
