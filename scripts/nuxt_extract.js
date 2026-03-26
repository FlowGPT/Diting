const fs = require('fs');
const path = require('path');

const htmlPath = '/Users/cuishijie/.openclaw/workspace/diting/resources/polybuzz/discover_full.html';
const html = fs.readFileSync(htmlPath, 'utf-8');

// 匹配 window.__NUXT__=[...]; 或 window.__NUXT__=(...);
const match = html.match(/window\.__NUXT__\s*=\s*(\{.*?\});/s) || html.match(/window\.__NUXT__\s*=\s*(\(.*\));/s);

if (match) {
    let nuxtStr = match[1];
    console.log("[*] 找到 __NUXT__ 数据，长度:", nuxtStr.length);
    
    try {
        // 使用 eval 安全获取 (在控制环境下)
        const data = eval(nuxtStr);
        
        // Nuxt 数据通常在 data 或 state 中
        // 我们遍历对象寻找包含 charId 或 name 的数组
        const findCharacters = (obj) => {
            let found = [];
            const stack = [obj];
            const seen = new Set();

            while (stack.length > 0) {
                const current = stack.pop();
                if (!current || typeof current !== 'object' || seen.has(current)) continue;
                seen.add(current);

                if (Array.isArray(current)) {
                    if (current.some(item => item && (item.charId || item.char_id))) {
                        found.push(...current);
                    }
                }
                
                for (let key in current) {
                    stack.push(current[key]);
                }
            }
            return found;
        };

        const characters = findCharacters(data);
        if (characters.length > 0) {
            console.log(`[+] 成功提取到 ${characters.length} 个 Bot！`);
            const outPath = '/Users/cuishijie/.openclaw/workspace/diting/resources/polybuzz/extracted_bots.json';
            fs.writeFileSync(outPath, JSON.stringify(characters, null, 2));
            console.log(`[✔] 数据已保存至: ${outPath}`);
            
            characters.slice(0, 5).forEach(c => {
                console.log(` - ${c.name || c.charName} (ID: ${c.charId})`);
            });
        } else {
            console.log("[-] 未在 __NUXT__ 中找到符合结构的 Bot 列表。数据可能在 payload.js 中。");
            // 记录一下获取到的 key 方便通过 key 继续找
            console.log("可用 Data Keys:", Object.keys(data.data || {}));
        }
    } catch (e) {
        console.error("[!] 解析失败:", e.message);
    }
} else {
    console.log("[-] 页面中未找到 window.__NUXT__ 标签。");
}
