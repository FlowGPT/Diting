const http = require('http');
const fs = require('fs');
const url = require('url');
const path = require('path');
const https = require('https');

// ── 视觉补全：调 OpenRouter vision 模型自动生成 tags + describe ──────────────
const ENRICH_MODEL = 'google/gemini-2.0-flash-001';
const ENRICH_API_KEY = (() => {
    const envPath = '/Users/cuishijie/.openclaw/workspace/diting/.env.vision';
    try {
        const lines = fs.readFileSync(envPath, 'utf-8').split('\n');
        for (const line of lines) {
            if (line.startsWith('OPENROUTER_API_KEY=')) return line.trim().split('=', 2)[1];
        }
    } catch(e) {}
    return process.env.OPENROUTER_API_KEY || '';
})();

const ENRICH_PROMPT = `You are analyzing an AI character avatar image for a roleplay chat app.
Answer ONLY with valid JSON (no markdown, no explanation):
{
  "is_ai_character": true or false,
  "character_type": "anime / realistic / fantasy / sci-fi / chibi / other",
  "gender": "male / female / unknown / non-human",
  "personality_tags": ["3-5 personality or archetype tags"],
  "content_tags": ["2-3 setting/genre tags"],
  "description": "One concise sentence describing this character's personality and archetype"
}
is_ai_character=false if the image shows real objects, logos, ads, food, animals without character persona, or anything unrelated to a fictional chat character.`;

function enrichBot(bot) {
    return new Promise((resolve) => {
        if (!ENRICH_API_KEY || !bot.avatar) return resolve(bot);
        const needsEnrich = (!bot.tags || bot.tags.length === 0) || !bot.describe;
        if (!needsEnrich) return resolve(bot);

        const payload = JSON.stringify({
            model: ENRICH_MODEL,
            max_tokens: 300,
            messages: [{
                role: 'user',
                content: [
                    { type: 'text', text: ENRICH_PROMPT },
                    { type: 'image_url', image_url: { url: bot.avatar } }
                ]
            }]
        });

        const options = {
            hostname: 'openrouter.ai',
            path: '/api/v1/chat/completions',
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${ENRICH_API_KEY}`,
                'HTTP-Referer': 'https://diting.local',
                'X-Title': 'Diting'
            }
        };

        const req = https.request(options, (res2) => {
            let data = '';
            res2.on('data', d => data += d);
            res2.on('end', () => {
                try {
                    const resp = JSON.parse(data);
                    const text = resp.choices?.[0]?.message?.content || '';
                    const jsonMatch = text.match(/\{[\s\S]*\}/);
                    if (!jsonMatch) return resolve(bot);
                    const parsed = JSON.parse(jsonMatch[0]);
                    if (parsed.is_ai_character === false) {
                        bot._filtered = true;
                        return resolve(bot);
                    }
                    const allTags = [...(parsed.personality_tags || []), ...(parsed.content_tags || [])];
                    if (!bot.tags || bot.tags.length === 0) bot.tags = allTags;
                    if (!bot.describe) bot.describe = parsed.description || '';
                    if (!bot.character_type) bot.character_type = parsed.character_type || '';
                    if (!bot.gender) bot.gender = parsed.gender || '';
                } catch(e) {}
                resolve(bot);
            });
        });
        req.on('error', () => resolve(bot));
        req.write(payload);
        req.end();
    });
}
// ─────────────────────────────────────────────────────────────────────────────

const PORT = 5142;
const SITE_PROFILES_PATH = '/Users/cuishijie/.openclaw/workspace/diting/resources/social/site_profiles.json';
const REDDIT_TABLE_PATH  = '/Users/cuishijie/.openclaw/workspace/diting/resources/social/reddit_posts.json';
const OPENROUTER_KEY     = process.env.OPENROUTER_API_KEY || '';

// SSE 客户端列表，用于 push 入库后主动推送刷新事件
const sseClients = new Set();

// ── OpenRouter LLM（Node.js 直调）──────────────────────────────────────────
function callOpenRouter(prompt, maxTokens = 900) {
    return new Promise((resolve) => {
        const https = require('https');
        const payload = JSON.stringify({
            model: 'google/gemini-2.0-flash-001',
            max_tokens: maxTokens,
            messages: [{ role: 'user', content: prompt }]
        });
        const r = https.request({
            hostname: 'openrouter.ai',
            path: '/api/v1/chat/completions',
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${OPENROUTER_KEY}`,
                'HTTP-Referer': 'https://diting.local',
                'X-Title': 'Diting',
            }
        }, (resp) => {
            let data = '';
            resp.on('data', d => data += d);
            resp.on('end', () => {
                try { resolve(JSON.parse(data).choices?.[0]?.message?.content || ''); }
                catch(e) { resolve(''); }
            });
        });
        r.on('error', () => resolve(''));
        r.write(payload);
        r.end();
    });
}

// ── 站点画像缓存（读/写）───────────────────────────────────────────────────
function loadSiteProfiles() {
    try { return JSON.parse(fs.readFileSync(SITE_PROFILES_PATH, 'utf-8')); } catch(e) { return {}; }
}
function saveSiteProfiles(profiles) {
    const tmp = SITE_PROFILES_PATH + '.tmp';
    fs.mkdirSync(require('path').dirname(SITE_PROFILES_PATH), { recursive: true });
    fs.writeFileSync(tmp, JSON.stringify(profiles, null, 2));
    fs.renameSync(tmp, SITE_PROFILES_PATH);
}
const DATA_PATH = '/Users/cuishijie/.openclaw/workspace/diting/resources/polybuzz/full_discovery.json';
const MARKET_PATH = '/Users/cuishijie/.openclaw/workspace/diting/resources/market/market_trend.json';
const PROGRESS_PATH = '/Users/cuishijie/.openclaw/workspace/diting/resources/polybuzz/crawl_progress.json';
const SW_KEYWORD_PATH = '/Users/cuishijie/.openclaw/workspace/diting/resources/similarweb/keyword_ai_roleplay_top100.json';
const SW_HIDDEN_PATH = '/Users/cuishijie/.openclaw/workspace/diting/resources/similarweb/keyword_hidden_domains.json';
const PIPIADS_DIR = '/Users/cuishijie/.openclaw/workspace/diting/resources/pipiads/';
const AG_DIR = '/Users/cuishijie/.openclaw/workspace/diting/resources/appgrowing/';
const AG_MATERIALS_DIR = '/Users/cuishijie/.openclaw/workspace/diting/resources/appgrowing/materials/';
const INBOX_PATH = '/Users/cuishijie/.openclaw/workspace/diting/resources/inbox.json';
const PAGE_SIZE = 24;

const server = http.createServer((req, res) => {
    res.setHeader('Cache-Control', 'no-store, no-cache, must-revalidate, proxy-revalidate');
    const parsedUrl = url.parse(req.url, true);
    const pathname = parsedUrl.pathname;
    const page = parseInt(parsedUrl.query.page) || 1;
    const searchQuery = (parsedUrl.query.q || '').trim().toLowerCase();
    const activeComp = parsedUrl.query.comp || 'polybuzz'; 

    let bots = [];
    let marketData = { records: [] };
    let progress = { currentTask: 'IDLE', completedCategories: 0, totalCategories: 0, totalBots: 0 };
    
    try {
        if (fs.existsSync(DATA_PATH)) bots = JSON.parse(fs.readFileSync(DATA_PATH, 'utf-8'));
        if (fs.existsSync(MARKET_PATH)) marketData = JSON.parse(fs.readFileSync(MARKET_PATH, 'utf-8'));
        if (fs.existsSync(PROGRESS_PATH)) progress = JSON.parse(fs.readFileSync(PROGRESS_PATH, 'utf-8'));
    } catch (e) {}

    // 确保竞品标记存在
    const processedBots = bots.map(b => {
        if (b.competitor) return b;
        const comp = (b.url && b.url.includes('joyland.ai')) ? 'joyland' : 
                     (b.url && b.url.includes('polybuzz.ai')) ? 'polybuzz' : 'other';
        return { ...b, competitor: comp };
    });

    // 从 bot 数据库读取竞品
    const botComps = [...new Set(processedBots.map(b => b.competitor))].filter(Boolean);
    // 从 AppGrowing overview 文件读取额外竞品
    let agCompsGlobal = [];
    try {
        agCompsGlobal = fs.readdirSync(AG_DIR)
            .filter(f => f.endsWith('_overview.json'))
            .map(f => { try { return JSON.parse(fs.readFileSync(AG_DIR + f, 'utf-8')).competitor; } catch(e) { return null; } })
            .filter(Boolean);
    } catch(e) {}
    const HIDDEN_COMPS = new Set(['rolechat', 'character_ai']);
    const competitors = [...new Set([...botComps, ...agCompsGlobal])].filter(c => c && !HIDDEN_COMPS.has(c));

    // 状态过滤逻辑
    let filteredBots = processedBots;
    if (activeComp !== 'all') {
        filteredBots = processedBots.filter(b => b.competitor === activeComp);
    }
    const tagSourceBots = filteredBots; // 标签统计应该响应竞品筛选

    // 按入库时间倒序排列，新入库的 bot 优先展示
    filteredBots = [...filteredBots].sort((a, b) => {
        if (!a.indexedAt && !b.indexedAt) return 0;
        if (!a.indexedAt) return 1;
        if (!b.indexedAt) return -1;
        return b.indexedAt.localeCompare(a.indexedAt);
    });

    if (searchQuery) {
        filteredBots = filteredBots.filter(b =>
            (b.name && b.name.toLowerCase().includes(searchQuery)) ||
            (b.id && b.id.toLowerCase().includes(searchQuery))
        );
    }

    // API: 写入 Bot 数据（串行队列，防止并发写竞态）
    if (pathname === '/api/bots/push' && req.method === 'POST') {
        let body = '';
        req.on('data', d => body += d);
        req.on('end', () => {
            // 把每次 push 任务加入串行队列，避免并发读写覆盖
            if (!global.__pushQueue) {
                global.__pushQueue = Promise.resolve();
            }
            global.__pushQueue = global.__pushQueue.then(async () => {
              try {
                const input = JSON.parse(body);
                // 支持单个 bot 或数组
                const incoming = Array.isArray(input) ? input : [input];

                // 读取现有数据库
                let allBots = [];
                try { allBots = JSON.parse(fs.readFileSync(DATA_PATH, 'utf-8')); } catch(e) {}
                const existingIds = new Set(allBots.map(b => b.id));

                let added = 0, updated = 0, enriched = 0;
                const now = new Date().toLocaleString('sv-SE', { timeZone: 'Asia/Shanghai', hour12: false }).slice(0, 16).replace('T', ' ');
                for (const bot of incoming) {
                    if (!bot.id) continue;
                    // 字段映射（兼容 golden-heart 原始格式 和 已映射格式）
                    let normalized = {
                        id: bot.id,
                        name: bot.name || bot.title || '',
                        chatCount: bot.chatCount || bot.total_chat_count || bot.chat_count || 0,
                        avatar: bot.avatar || bot.avatar_url || bot.thumbnailURL || '',
                        subtitle: bot.subtitle || bot.brief || bot.description || '',
                        url: bot.url || bot.chat_url || `https://www.polybuzz.ai/character/chat/${bot.slug || bot.id}`,
                        tags: bot.tags || [],
                        describe: bot.describe || '',
                        competitor: bot.competitor || 'polybuzz'
                    };
                    // 缺 tags 或 describe 时自动视觉补全
                    const hadTags = normalized.tags.length > 0;
                    const hadDesc = !!normalized.describe;
                    normalized = await enrichBot(normalized);
                    if ((!hadTags && normalized.tags.length > 0) || (!hadDesc && normalized.describe)) enriched++;

                    if (existingIds.has(bot.id)) {
                        // 更新已有（用新数据覆盖，保留原 indexedAt）
                        const idx = allBots.findIndex(b => b.id === bot.id);
                        allBots[idx] = { ...allBots[idx], ...normalized };
                        updated++;
                    } else {
                        // 新 bot：写入精确入库时间
                        normalized.indexedAt = now;
                        allBots.push(normalized);
                        existingIds.add(bot.id);
                        added++;
                    }
                }

                fs.writeFileSync(DATA_PATH, JSON.stringify(allBots, null, 2));

                // 广播 SSE 刷新事件给所有 dashboard 客户端
                const event = `event: stats-updated\ndata: ${JSON.stringify({ added, updated, total: allBots.length })}\n\n`;
                sseClients.forEach(client => { try { client.write(event); } catch(e) { sseClients.delete(client); } });

                // 向量化已改为手动触发，不再自动增量更新

                res.writeHead(200, { 'Content-Type': 'application/json' });
                res.end(JSON.stringify({ ok: true, added, updated, enriched, total: allBots.length }));
              } catch(e) {
                res.writeHead(400, { 'Content-Type': 'application/json' });
                res.end(JSON.stringify({ ok: false, error: e.message }));
              }
            }).catch(e => {
                try { res.writeHead(500); res.end(JSON.stringify({ ok: false, error: e.message })); } catch(_) {}
            });
        });
        return;
    }

    // API: 隐藏/恢复关键词域名
    if (pathname === '/api/keyword/hide' && req.method === 'POST') {
        let body = '';
        req.on('data', d => body += d);
        req.on('end', () => {
            try {
                const { domain, restore } = JSON.parse(body);
                let hidden = [];
                try { hidden = JSON.parse(fs.readFileSync(SW_HIDDEN_PATH, 'utf-8')); } catch(e) {}
                if (restore) {
                    hidden = hidden.filter(d => d !== domain);
                } else {
                    if (!hidden.includes(domain)) hidden.push(domain);
                }
                fs.writeFileSync(SW_HIDDEN_PATH, JSON.stringify(hidden, null, 2));
                res.writeHead(200, { 'Content-Type': 'application/json' });
                res.end(JSON.stringify({ ok: true, hidden }));
            } catch(e) {
                res.writeHead(400); res.end('{"ok":false}');
            }
        });
        return;
    }

    if (pathname === '/api/jobs-proxy') {
        // 代理转发 5200/jobs 给前端（避免跨端口 CORS 问题）
        http.get('http://localhost:5200/jobs', (r) => {
            let data = '';
            r.on('data', d => data += d);
            r.on('end', () => {
                res.writeHead(200, { 'Content-Type': 'application/json' });
                res.end(data);
            });
        }).on('error', () => {
            res.writeHead(200, { 'Content-Type': 'application/json' });
            res.end('[]');
        });
        return;
    }

    // SSE：前端订阅推送事件
    // 静态：viz HTML 文件
    if (pathname.startsWith('/viz/')) {
        const filePath = '/Users/cuishijie/.openclaw/workspace/diting/resources' + pathname;
        if (fs.existsSync(filePath)) {
            res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
            res.end(fs.readFileSync(filePath));
        } else {
            res.writeHead(404); res.end('Not found');
        }
        return;
    }

    // API: 触发 viz 重新生成
    // API: 外部推送域名 → 触发 site-info 分析 + 站内信
    // POST /api/domain/push  body: { "domain": "example.ai" }
    //   或批量: { "domains": ["a.ai", "b.com"] }
    // 异步处理，立刻返回 202，后台跑分析
    if (pathname === '/api/domain/push' && req.method === 'POST') {
        let body = '';
        req.on('data', d => body += d);
        req.on('end', () => {
            try {
                const input = JSON.parse(body);
                const domains = input.domains
                    ? (Array.isArray(input.domains) ? input.domains : [input.domains])
                    : (input.domain ? [input.domain] : []);
                if (!domains.length) {
                    res.writeHead(400, { 'Content-Type': 'application/json' });
                    res.end(JSON.stringify({ ok: false, error: '需要 domain 或 domains 字段' }));
                    return;
                }
                res.writeHead(202, { 'Content-Type': 'application/json' });
                res.end(JSON.stringify({ ok: true, queued: domains.length, domains }));

                // 后台逐个分析（串行，避免并发过多）
                (async () => {
                    for (const domain of domains) {
                        try {
                            // 复用 /api/site-info 的逻辑：构造内部请求
                            await new Promise((resolve) => {
                                const payload = JSON.stringify({ domain });
                                const r = require('http').request({
                                    hostname: 'localhost', port: PORT, path: '/api/site-info', method: 'POST',
                                    headers: { 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(payload) }
                                }, (resp) => { resp.resume(); resp.on('end', resolve); });
                                r.on('error', resolve);
                                r.write(payload); r.end();
                            });
                        } catch(e) {}
                        // 每个域名间隔 2 秒
                        await new Promise(r => setTimeout(r, 2000));
                    }
                })();
            } catch(e) {
                res.writeHead(400, { 'Content-Type': 'application/json' });
                res.end(JSON.stringify({ ok: false, error: e.message }));
            }
        });
        return;
    }

    if (pathname === '/api/vec-regen' && req.method === 'POST') {
        if (!_vizGenerating) {
            _vizGenerating = true; _vizDone = false;
            const { spawn } = require('child_process');
            const child = spawn(VENV_PY, [VIZ_GEN], { detached: true, stdio: 'ignore' });
            child.unref();
            child.on && child.on('close', () => { _vizGenerating = false; _vizDone = true; });
        }
        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ ok: true }));
        return;
    }

    // API: 站点画像（缓存优先，无缓存则拉取 + AI 分析 + 入库）
    if (pathname === '/api/site-info' && req.method === 'POST') {
        let body = '';
        req.on('data', d => body += d);
        req.on('end', async () => {
            const httpClient = require('http');
            function ghPost(p, payload) {
                return new Promise((resolve) => {
                    const data = JSON.stringify(payload);
                    const r = httpClient.request({ hostname: 'localhost', port: 5200, path: p, method: 'POST',
                        headers: { 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(data) }
                    }, (resp) => { let buf = ''; resp.on('data', d => buf += d); resp.on('end', () => { try { resolve(JSON.parse(buf)); } catch(e) { resolve({}); } }); });
                    r.on('error', () => resolve({})); r.write(data); r.end();
                });
            }
            function ghGet(p) {
                return new Promise((resolve) => {
                    httpClient.get({ hostname: 'localhost', port: 5200, path: p }, (resp) => {
                        let buf = ''; resp.on('data', d => buf += d); resp.on('end', () => { try { resolve(JSON.parse(buf)); } catch(e) { resolve({}); } });
                    }).on('error', () => resolve({}));
                });
            }

            try {
                const { domain, force } = JSON.parse(body);

                // ── 1. 查缓存 ──────────────────────────────────────────
                const profiles = loadSiteProfiles();
                if (profiles[domain] && !force) {
                    res.writeHead(200, { 'Content-Type': 'application/json' });
                    res.end(JSON.stringify({ ...profiles[domain], cached: true }));
                    return;
                }

                // ── 2. 从 golden-heart 拉网站原始信息 ──────────────────
                let rawSite = {};
                try {
                    const jobResp = await ghPost('/scrape/website/info', { url: `https://${domain}` });
                    const jid = jobResp.job_id;
                    if (jid) {
                        for (let i = 0; i < 25; i++) {
                            await new Promise(r => setTimeout(r, 1200));
                            const job = await ghGet(`/jobs/${jid}`);
                            if (job.status === 'completed') {
                                const r = await ghGet(`/jobs/${jid}/result`);
                                rawSite = (r.data && r.data[0]) || {};
                                break;
                            } else if (job.status === 'failed') break;
                        }
                    }
                } catch(e) { rawSite = { error: e.message }; }

                // ── 3. 社群讨论帖子：社群表 + golden-heart 实时补充 ──────
                let redditPosts = [];
                const kw = domain.replace(/\.(ai|com|io|app|net|org)$/, '').toLowerCase();

                // 先查社群表
                try {
                    if (fs.existsSync(REDDIT_TABLE_PATH)) {
                        const all = JSON.parse(fs.readFileSync(REDDIT_TABLE_PATH, 'utf-8'));
                        redditPosts = all.filter(p => {
                            const text = ((p.title||'') + ' ' + (p.selftext||'')).toLowerCase();
                            return text.includes(domain.toLowerCase()) || text.includes(kw);
                        }).sort((a, b) => (b.score||0) - (a.score||0));
                    }
                } catch(e) {}

                // 社群表不足 5 条时，调 golden-heart 社群搜索补充
                if (redditPosts.length < 5) {
                    try {
                        // 1) brand keyword search
                        const searchJob = await ghPost('/scrape/reddit/search', {
                            keywords: [kw, domain],
                            sort: 'relevance',
                            time_filter: 'month',
                            limit: 30,
                        });
                        // 2) 查竞品相关子版块（热度排序）
                        const subJob = await ghPost('/scrape/reddit/subreddit', {
                            subreddits: ['CharacterAI', 'CharacterAIrunaways', 'talkie', 'CrushonAI', 'SillyTavern'],
                            sort: 'hot',
                            limit: 20,
                        });

                        // 轮询两个 job 完成（最多 20 秒）
                        const pollJob = async (jid) => {
                            for (let i = 0; i < 20; i++) {
                                await new Promise(r => setTimeout(r, 1000));
                                const job = await ghGet(`/jobs/${jid}`);
                                if (job.status === 'completed' || job.status === 'failed') return job;
                            }
                            return {};
                        };

                        const [sJob, rJob] = await Promise.all([
                            searchJob.job_id ? pollJob(searchJob.job_id) : Promise.resolve({}),
                            subJob.job_id ? pollJob(subJob.job_id) : Promise.resolve({}),
                        ]);

                        // 读结果文件并 upsert 社群表
                        const existingIds = new Set(redditPosts.map(p => p.id));
                        const newPosts = [];

                        for (const job of [sJob, rJob]) {
                            const resultFile = job.result_file;
                            if (resultFile && fs.existsSync(resultFile)) {
                                try {
                                    const rd = JSON.parse(fs.readFileSync(resultFile, 'utf-8'));
                                    for (const posts of Object.values(rd.results || {})) {
                                        for (const p of posts) {
                                            if (p.id && !existingIds.has(p.id)) {
                                                newPosts.push(p);
                                                existingIds.add(p.id);
                                            }
                                        }
                                    }
                                } catch(e) {}
                            }
                        }

                        // upsert 进社群表
                        if (newPosts.length > 0) {
                            let table = [];
                            try { table = JSON.parse(fs.readFileSync(REDDIT_TABLE_PATH, 'utf-8')); } catch(e) {}
                            const tableIds = new Set(table.map(p => p.id));
                            for (const p of newPosts) { if (!tableIds.has(p.id)) table.push(p); }
                            const tmp = REDDIT_TABLE_PATH + '.tmp';
                            fs.mkdirSync(require('path').dirname(REDDIT_TABLE_PATH), { recursive: true });
                            fs.writeFileSync(tmp, JSON.stringify(table, null, 2));
                            fs.renameSync(tmp, REDDIT_TABLE_PATH);
                        }

                        // 过滤出与本域名相关的新帖
                        const relevantNew = newPosts.filter(p => {
                            const text = ((p.title||'') + ' ' + (p.selftext||'')).toLowerCase();
                            return text.includes(domain.toLowerCase()) || text.includes(kw);
                        });
                        redditPosts = [...redditPosts, ...relevantNew]
                            .sort((a, b) => (b.score||0) - (a.score||0));

                    } catch(e) { /* reddit 补充失败不影响主流程 */ }
                }

                redditPosts = redditPosts.slice(0, 30);

                // ── 4. AI 分析产品定位 ─────────────────────────────────
                const siteContext = [
                    rawSite.title ? `标题: ${rawSite.title}` : '',
                    rawSite.description ? `描述: ${rawSite.description}` : '',
                    rawSite.content ? `页面内容摘要: ${(rawSite.content||'').slice(0, 1500)}` : '',
                ].filter(Boolean).join('\n');

                const sitePrompt = `你是 AI 角色扮演产品的竞品分析师。

以下是竞品 ${domain} 的网站信息：
${siteContext || '（无法获取网站内容）'}

请输出 JSON（不要 markdown 包裹）：
{
  "positioning": "一句话产品定位（20字内）",
  "summary": "产品介绍（3-4句话，中文）",
  "target_users": "目标用户群体",
  "core_features": ["核心功能1", "核心功能2", "核心功能3"],
  "differentiators": "与 emochi 相比的差异化点",
  "tags": ["标签1", "标签2", "标签3"]
}`;

                let siteAnalysis = {};
                try {
                    const aiResp = await callOpenRouter(sitePrompt, 600);
                    const jsonMatch = aiResp.match(/\{[\s\S]*\}/);
                    if (jsonMatch) siteAnalysis = JSON.parse(jsonMatch[0]);
                } catch(e) {}

                // ── 5. AI 分析社群讨论 ────────────────────────
                let redditAnalysis = '';
                if (redditPosts.length > 0) {
                    const postsSummary = redditPosts.slice(0, 15).map((p, i) =>
                        `${i+1}. [↑${p.score}] ${p.title} (r/${p.subreddit})`
                    ).join('\n');

                    const redditPrompt = `你是竞品分析师，以下是关于 ${domain} 的社群讨论帖（按热度排序）：

${postsSummary}

请用中文分析（3-4句话）：
1. 用户对该产品的主要评价和态度
2. 常被提到的优缺点或争议点
3. 对 emochi 产品策略的启示

直接输出分析文字，不要标题或列表格式。`;

                    redditAnalysis = await callOpenRouter(redditPrompt, 400);
                }

                // ── 6. 组装 & 入库 ────────────────────────────────────
                const profile = {
                    domain,
                    title: rawSite.title || domain,
                    favicon: rawSite.favicon || '',
                    positioning: siteAnalysis.positioning || '',
                    summary: siteAnalysis.summary || rawSite.description || '',
                    target_users: siteAnalysis.target_users || '',
                    core_features: siteAnalysis.core_features || [],
                    differentiators: siteAnalysis.differentiators || '',
                    tags: siteAnalysis.tags || [],
                    reddit_posts: redditPosts.slice(0, 20),
                    reddit_total: redditPosts.length,
                    reddit_analysis: redditAnalysis,
                    raw_error: rawSite.error || null,
                    analyzed_at: new Date().toLocaleString('sv-SE', { timeZone: 'Asia/Shanghai' }).slice(0, 16),
                };

                const isNewDomain = !profiles[domain];
                profiles[domain] = profile;
                saveSiteProfiles(profiles);

                // ── 首次入库 → 推站内信 ───────────────────────────────
                if (isNewDomain) {
                    try {
                        const tagsHtml = (profile.tags||[]).map(t =>
                            `<span style="background:rgba(118,115,255,0.12);border:1px solid rgba(118,115,255,0.2);border-radius:20px;padding:2px 9px;font-size:11px;color:#a0a0ff;">${t}</span>`
                        ).join(' ');
                        const featuresHtml = (profile.core_features||[]).map(f =>
                            `<div style="display:flex;gap:8px;margin-bottom:5px;"><span style="color:#7673ff;">▸</span><span style="color:#ccc;font-size:13px;">${f}</span></div>`
                        ).join('');
                        const postsHtml = (profile.reddit_posts||[]).slice(0,5).map(p =>
                            `<div style="padding:7px 0;border-bottom:1px solid rgba(255,255,255,0.04);">
                                <a href="${p.permalink||'#'}" target="_blank" style="color:#a0a0ff;font-size:12px;text-decoration:none;">${p.title||''}</a>
                                <div style="font-size:11px;color:#555;margin-top:2px;">r/${p.subreddit||''} · ↑${p.score||0}</div>
                             </div>`
                        ).join('');

                        const inboxBody = `<div style="font-family:-apple-system,sans-serif;color:#ccc;line-height:1.6;">
  <div style="display:flex;align-items:center;gap:12px;margin-bottom:16px;">
    ${profile.favicon ? `<img src="${profile.favicon}" style="width:36px;height:36px;border-radius:10px;object-fit:cover;" onerror="this.style.display='none'">` : ''}
    <div><div style="font-size:18px;font-weight:700;color:#fff;">${profile.title||domain}</div>
    <a href="https://${domain}" target="_blank" style="font-size:12px;color:#555;text-decoration:none;">${domain} ↗</a></div>
  </div>
  ${tagsHtml ? `<div style="display:flex;flex-wrap:wrap;gap:6px;margin-bottom:16px;">${tagsHtml}</div>` : ''}
  <div style="background:rgba(118,115,255,0.08);border:1px solid rgba(118,115,255,0.15);border-radius:12px;padding:14px;margin-bottom:14px;">
    <div style="font-size:10px;color:#7673ff;text-transform:uppercase;letter-spacing:1px;font-weight:600;margin-bottom:6px;">🎯 产品定位</div>
    <div style="font-size:15px;font-weight:700;color:#e0e0e0;">${profile.positioning||'—'}</div>
  </div>
  <div style="background:rgba(255,255,255,0.03);border-radius:12px;padding:14px;margin-bottom:14px;">
    <div style="font-size:10px;color:#8b8e9f;text-transform:uppercase;letter-spacing:1px;font-weight:600;margin-bottom:8px;">📋 产品介绍</div>
    <p style="color:#ccc;font-size:13px;line-height:1.8;margin:0 0 10px;">${profile.summary||'—'}</p>
    ${profile.target_users ? `<div style="font-size:12px;color:#8b8e9f;">👥 目标用户：<span style="color:#ccc;">${profile.target_users}</span></div>` : ''}
  </div>
  ${featuresHtml ? `<div style="background:rgba(255,255,255,0.03);border-radius:12px;padding:14px;margin-bottom:14px;">
    <div style="font-size:10px;color:#8b8e9f;text-transform:uppercase;letter-spacing:1px;font-weight:600;margin-bottom:8px;">⚡ 核心功能</div>${featuresHtml}</div>` : ''}
  ${profile.differentiators ? `<div style="background:rgba(0,212,170,0.06);border:1px solid rgba(0,212,170,0.15);border-radius:12px;padding:14px;margin-bottom:14px;">
    <div style="font-size:10px;color:#00d4aa;text-transform:uppercase;letter-spacing:1px;font-weight:600;margin-bottom:6px;">🔍 vs emochi 差异点</div>
    <div style="font-size:13px;color:#ccc;line-height:1.6;">${profile.differentiators}</div></div>` : ''}
  ${profile.reddit_analysis ? `<div style="background:rgba(255,159,67,0.06);border:1px solid rgba(255,159,67,0.15);border-radius:12px;padding:14px;margin-bottom:14px;">
    <div style="font-size:10px;color:#ff9f43;text-transform:uppercase;letter-spacing:1px;font-weight:600;margin-bottom:8px;">💬 社群讨论分析（${profile.reddit_total||0} 条）</div>
    <div style="font-size:13px;color:#ccc;line-height:1.8;">${profile.reddit_analysis}</div></div>` : ''}
  ${postsHtml ? `<div style="font-size:10px;color:#8b8e9f;text-transform:uppercase;letter-spacing:1px;font-weight:600;margin-bottom:10px;">💬 社群讨论</div>${postsHtml}` : ''}
</div>`;

                        const inbox = fs.existsSync(INBOX_PATH) ? JSON.parse(fs.readFileSync(INBOX_PATH, 'utf-8')) : [];
                        const newId = Math.max(...inbox.map(m => m.id || 0), 0) + 1;
                        inbox.unshift({
                            id: newId,
                            subject: `🌐 ${profile.title || domain} · 新竞品快速画像`,
                            preview: profile.positioning || (profile.summary||'').slice(0, 60) || domain,
                            time: profile.analyzed_at,
                            unread: true,
                            body: inboxBody,
                        });
                        const tmpInbox = INBOX_PATH + '.tmp';
                        fs.writeFileSync(tmpInbox, JSON.stringify(inbox, null, 2));
                        fs.renameSync(tmpInbox, INBOX_PATH);
                    } catch(e) { /* 站内信失败不影响主响应 */ }
                }

                res.writeHead(200, { 'Content-Type': 'application/json' });
                res.end(JSON.stringify({ ...profile, cached: false }));

            } catch(e) {
                res.writeHead(200, { 'Content-Type': 'application/json' });
                res.end(JSON.stringify({ error: e.message }));
            }
        });
        return;
    }

    // API: 社群讨论（从社群表查询 + 实时补充）
    if (pathname === '/api/site-reddit' && req.method === 'POST') {
        let body = '';
        req.on('data', d => body += d);
        req.on('end', () => {
            try {
                const { domain } = JSON.parse(body);
                const REDDIT_TABLE = '/Users/cuishijie/.openclaw/workspace/diting/resources/social/reddit_posts.json';
                let posts = [];
                if (fs.existsSync(REDDIT_TABLE)) {
                    const all = JSON.parse(fs.readFileSync(REDDIT_TABLE, 'utf-8'));
                    const keyword = domain.replace(/\.(ai|com|io|app|net)$/, '').toLowerCase();
                    posts = all.filter(p => {
                        const text = ((p.title||'') + ' ' + (p.selftext||'')).toLowerCase();
                        return text.includes(domain.toLowerCase()) || text.includes(keyword);
                    }).sort((a, b) => (b.score||0) - (a.score||0));
                }
                res.writeHead(200, { 'Content-Type': 'application/json' });
                res.end(JSON.stringify({ posts: posts.slice(0, 20), total: posts.length }));
            } catch(e) {
                res.writeHead(200, { 'Content-Type': 'application/json' });
                res.end(JSON.stringify({ posts: [], total: 0, error: e.message }));
            }
        });
        return;
    }

    // API: 轮询 viz 生成状态
    if (pathname === '/api/vec-regen-status') {
        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ generating: _vizGenerating, done: _vizDone }));
        return;
    }

    // API: 向量化进程是否在运行（检测 vec_update.py / vec_build.py 进程）
    if (pathname === '/api/vec-running') {
        const { execSync } = require('child_process');
        let running = false;
        try {
            const out = execSync('ps aux', { timeout: 3000 }).toString();
            running = out.includes('vec_update.py') || out.includes('vec_build.py') || _vizGenerating;
        } catch(e) { running = _vizGenerating; }
        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ running }));
        return;
    }

    if (pathname === '/api/events') {
        res.writeHead(200, {
            'Content-Type': 'text/event-stream',
            'Cache-Control': 'no-cache',
            'Connection': 'keep-alive',
            'Access-Control-Allow-Origin': '*'
        });
        res.write(': connected\n\n');
        sseClients.add(res);
        req.on('close', () => sseClients.delete(res));
        return;
    }

    if (pathname === '/api/dashboard-stats') {
        // 实时统计数据，供 dashboard 前端轮询
        try {
            const liveBots = JSON.parse(fs.readFileSync(DATA_PATH, 'utf-8'));
            const toInt = v => { try { return parseInt(v) || 0; } catch { return 0; } };
            const compCount = {};
            const tagCount = {};
            liveBots.forEach(b => {
                const c = b.competitor || 'unknown';
                compCount[c] = (compCount[c] || 0) + 1;
                (b.tags || []).forEach(t => { tagCount[t] = (tagCount[t] || 0) + 1; });
            });
            const totalChats = liveBots.reduce((s, b) => s + toInt(b.chatCount), 0);
            const topBots = [...liveBots].sort((a,b) => toInt(b.chatCount) - toInt(a.chatCount)).slice(0, 8);
            const recentBots = [...liveBots].filter(b => b.indexedAt).sort((a,b) => b.indexedAt.localeCompare(a.indexedAt)).slice(0, 20);
            res.writeHead(200, { 'Content-Type': 'application/json' });
            res.end(JSON.stringify({
                total: liveBots.length,
                totalChats,
                tagCount: Object.keys(tagCount).length,
                compCount,
                topTags: Object.entries(tagCount).sort((a,b)=>b[1]-a[1]).slice(0,10),
                topBots: topBots.map(b => ({ name: b.name, avatar: b.avatar, chatCount: toInt(b.chatCount), competitor: b.competitor })),
                recentBots: recentBots.map(b => ({ name: b.name, competitor: b.competitor, indexedAt: b.indexedAt, chatCount: toInt(b.chatCount), avatar: b.avatar || '', tags: (b.tags || []).slice(0, 3) })),
                todayCount: liveBots.filter(b => (b.indexedAt||'').startsWith(new Date().toLocaleDateString('sv-SE',{timeZone:'Asia/Shanghai'}))).length,
            }));
        } catch(e) {
            res.writeHead(500); res.end('{}');
        }
        return;
    }

    // API: 素材库查询
    // GET /api/materials?competitor=emochi&source=pipiads&page=1&page_size=20&q=关键词
    // source: pipiads | appgrowing | all（默认 all）
    if (pathname === '/api/materials') {
        try {
            const q      = parsedUrl.query;
            const comp   = (q.competitor || '').toLowerCase().replace(/[^a-z0-9_]/g, '');
            const source = q.source || 'all';
            const page   = Math.max(1, parseInt(q.page) || 1);
            const size   = Math.min(100, Math.max(1, parseInt(q.page_size) || 20));
            const kw     = (q.q || '').toLowerCase().trim();

            let items = [];

            // ── Pipiads ──────────────────────────────────────────
            if (source === 'pipiads' || source === 'all') {
                const pipiFile = PIPIADS_DIR + (comp ? `${comp}_ads_all.json` : '');
                const pipiFiles = comp
                    ? (fs.existsSync(pipiFile) ? [pipiFile] : [])
                    : fs.readdirSync(PIPIADS_DIR).filter(f => f.endsWith('_ads_all.json')).map(f => PIPIADS_DIR + f);
                pipiFiles.forEach(f => {
                    try {
                        const d = JSON.parse(fs.readFileSync(f, 'utf-8'));
                        const ads = d.data || [];
                        ads.forEach(ad => items.push({
                            source: 'pipiads',
                            competitor: d.competitor || comp,
                            id: ad.ad_id,
                            title: ad.app_title || ad.desc || '',
                            desc: ad.desc || '',
                            cover: ad.cover || '',
                            video_url: ad.video_url || '',
                            play_count: ad.play_count || 0,
                            hot_value: ad.hot_value || 0,
                            put_days: ad.put_days || 0,
                            duration: ad.duration || '',
                            button_text: ad.button_text || '',
                            hook: ad.ai_analysis_main_hook || '',
                            script: ad.ai_analysis_script || '',
                            created_at: ad.ad_create_time || '',
                            format: 'video',
                        }));
                    } catch(e) {}
                });
            }

            // ── AppGrowing ────────────────────────────────────────
            if (source === 'appgrowing' || source === 'all') {
                const agDir = AG_MATERIALS_DIR;
                const agFiles = comp
                    ? (fs.existsSync(agDir + `${comp}_materials_all.json`) ? [agDir + `${comp}_materials_all.json`] : [])
                    : fs.readdirSync(agDir).filter(f => f.endsWith('_materials_all.json')).map(f => agDir + f);
                agFiles.forEach(f => {
                    try {
                        const d = JSON.parse(fs.readFileSync(f, 'utf-8'));
                        const mats = d.data || [];
                        const compName = d.competitor || f.split('/').pop().replace('_materials_all.json', '');
                        mats.forEach(m => items.push({
                            source: 'appgrowing',
                            competitor: compName,
                            id: m.id,
                            title: m.slogan || '',
                            desc: m.slogan || '',
                            cover: m.cover || '',
                            video_url: m.media_url || '',
                            play_count: m.exposure || 0,
                            hot_value: m.similar_cnt || 0,
                            put_days: m.endDate && m.startDate
                                ? Math.round((new Date(m.endDate) - new Date(m.startDate)) / 86400000)
                                : 0,
                            duration: m.duration || '',
                            button_text: '',
                            hook: '',
                            script: '',
                            created_at: m.startDate || '',
                            format: m.type === 201 ? 'image' : 'video',
                            media: m.media || '',
                            area: m.area || '',
                            tags: m.tags || [],
                        }));
                    } catch(e) {}
                });
            }

            // ── 关键词过滤 ─────────────────────────────────────────
            if (kw) {
                items = items.filter(it =>
                    (it.title || '').toLowerCase().includes(kw) ||
                    (it.desc || '').toLowerCase().includes(kw) ||
                    (it.hook || '').toLowerCase().includes(kw) ||
                    (it.competitor || '').toLowerCase().includes(kw)
                );
            }

            // ── 排序：热度降序 ─────────────────────────────────────
            items.sort((a, b) => (b.play_count || 0) - (a.play_count || 0));

            // ── 分页 ───────────────────────────────────────────────
            const total = items.length;
            const pages = Math.ceil(total / size);
            const sliced = items.slice((page - 1) * size, page * size);

            res.writeHead(200, { 'Content-Type': 'application/json' });
            res.end(JSON.stringify({
                ok: true,
                total,
                page,
                page_size: size,
                pages,
                competitor: comp || 'all',
                source,
                keyword: kw,
                items: sliced,
            }));
        } catch(e) {
            res.writeHead(500, { 'Content-Type': 'application/json' });
            res.end(JSON.stringify({ ok: false, error: e.message }));
        }
        return;
    }

    // API: 向量库统计（供 dashboard 卡片使用）
    if (pathname === '/api/vec-stats') {
        try {
            const { execFileSync } = require('child_process');
            const VENV_PY = '/Users/cuishijie/.openclaw/workspace/diting/.venv/bin/python3';
            const script = `
import chromadb, json
from collections import Counter
from itertools import chain
from datetime import datetime, timezone

client = chromadb.PersistentClient('/Users/cuishijie/.openclaw/workspace/diting/resources/vector_db')
col = client.get_collection('bots')
count = col.count()

r = col.get(limit=count, include=['metadatas'])
metas = r['metadatas']

# 从 JSON DB 取总数
import os
db_path = '/Users/cuishijie/.openclaw/workspace/diting/resources/polybuzz/full_discovery.json'
db_total = 0
try:
    with open(db_path) as f:
        db_total = len(json.load(f))
except: pass

comp_count = Counter(m.get('competitor','unknown') for m in metas)
all_tags = list(chain.from_iterable((m.get('tags','') or '').split(',') for m in metas))
tag_count = Counter(t.strip() for t in all_tags if t.strip())

today = datetime.now(timezone.utc).strftime('%Y-%m-%d')
yesterday = datetime.now(timezone.utc).strftime('%Y-%m-%')
import re
today_metas = [m for m in metas if (m.get('indexedAt','') or '').startswith(today)]
yest_date = (datetime.now(timezone.utc).replace(day=datetime.now(timezone.utc).day-1)).strftime('%Y-%m-%d') if datetime.now(timezone.utc).day > 1 else today
yest_metas = [m for m in metas if (m.get('indexedAt','') or '').startswith(yest_date)]

yest_tags = set(chain.from_iterable((m.get('tags','') or '').split(',') for m in yest_metas))
today_tag_count = Counter(t.strip() for m in today_metas for t in (m.get('tags','') or '').split(',') if t.strip())
new_tags = [(t,c) for t,c in sorted(today_tag_count.items(), key=lambda x:-x[1]) if t and t not in yest_tags][:8]

print(json.dumps({
    'vec_total': count,
    'db_total': db_total,
    'coverage': round(count/db_total*100, 1) if db_total else 0,
    'top_tags': tag_count.most_common(10),
    'comp_dist': dict(comp_count.most_common()),
    'today_count': len(today_metas),
    'yest_count': len(yest_metas),
    'new_tags': new_tags,
    'last_update': max((m.get('indexedAt','') or '' for m in metas), default=''),
    'unique_tags': len(tag_count),
}))
`;
            const out = execFileSync(VENV_PY, ['-c', script], { timeout: 15000 }).toString();
            res.writeHead(200, { 'Content-Type': 'application/json' });
            res.end(out.trim());
        } catch(e) {
            res.writeHead(500); res.end(JSON.stringify({ error: e.message }));
        }
        return;
    }

    if (pathname === '/api/inbox') {
        if (req.method === 'GET') {
            try {
                const msgs = fs.existsSync(INBOX_PATH) ? JSON.parse(fs.readFileSync(INBOX_PATH, 'utf-8')) : [];
                res.writeHead(200, { 'Content-Type': 'application/json' });
                res.end(JSON.stringify(msgs));
            } catch(e) { res.writeHead(500); res.end('[]'); }
            return;
        }
        if (req.method === 'POST') {
            let body = '';
            req.on('data', d => body += d);
            req.on('end', () => {
                try {
                    const payload = JSON.parse(body);
                    const msgs = fs.existsSync(INBOX_PATH) ? JSON.parse(fs.readFileSync(INBOX_PATH, 'utf-8')) : [];
                    if (payload.id !== undefined) {
                        // 标记已读
                        const msg = msgs.find(m => m.id === payload.id);
                        if (msg) msg.unread = false;
                    }
                    if (payload.pin !== undefined) {
                        const msg = msgs.find(m => m.id === payload.pin);
                        if (msg) { msg.pinned = true; msg.pinnedAt = Date.now(); }
                    }
                    if (payload.unpin !== undefined) {
                        const msg = msgs.find(m => m.id === payload.unpin);
                        if (msg) { msg.pinned = false; delete msg.pinnedAt; }
                    }
                    fs.writeFileSync(INBOX_PATH, JSON.stringify(msgs, null, 2));
                    res.writeHead(200, { 'Content-Type': 'application/json' });
                    res.end(JSON.stringify({ ok: true }));
                } catch(e) { res.writeHead(400); res.end('{"ok":false}'); }
            });
            return;
        }
    }

    if (pathname === '/api/inbox/delete' && req.method === 'POST') {
        let body = '';
        req.on('data', d => body += d);
        req.on('end', () => {
            try {
                const { id } = JSON.parse(body);
                const msgs = fs.existsSync(INBOX_PATH) ? JSON.parse(fs.readFileSync(INBOX_PATH, 'utf-8')) : [];
                const filtered = msgs.filter(m => m.id !== id);
                fs.writeFileSync(INBOX_PATH, JSON.stringify(filtered, null, 2));
                res.writeHead(200, { 'Content-Type': 'application/json' });
                res.end(JSON.stringify({ ok: true, deleted: msgs.length - filtered.length }));
            } catch(e) { res.writeHead(400); res.end('{"ok":false}'); }
        });
        return;
    }

    if (pathname === '/dashboard') {
        renderDashboardPage(res, bots, progress, activeComp, competitors, bots.length);
    } else if (pathname === '/market') {
        renderMarketPage(res, marketData, progress, activeComp, competitors, bots.length);
    } else if (pathname === '/tags') {
        renderTagsPage(res, tagSourceBots, progress, activeComp, competitors, bots.length);
    } else if (pathname === '/universe') {
        renderUniversePage(res, competitors, bots.length, progress, activeComp);
        return;
    } else if (pathname === '/adboard') {
        let adFiles = [];
        try { adFiles = fs.readdirSync(PIPIADS_DIR).filter(f => f.endsWith('_ads_all.json')); } catch(e) {}
        const allAdsData = adFiles.map(f => {
            try { return JSON.parse(fs.readFileSync(PIPIADS_DIR + f, 'utf-8')); } catch(e) { return null; }
        }).filter(Boolean);
        let agFiles = [];
        try { agFiles = fs.readdirSync(AG_DIR).filter(f => f.endsWith('_overview.json')); } catch(e) {}
        const agData = agFiles.map(f => {
            try { return JSON.parse(fs.readFileSync(AG_DIR + f, 'utf-8')); } catch(e) { return null; }
        }).filter(Boolean);
        renderAdBoardPage(res, allAdsData, agData, activeComp, competitors, bots.length, progress);
        return;
    } else if (pathname === '/ads') {
        let adsFiles = [];
        try { adsFiles = fs.readdirSync(PIPIADS_DIR).filter(f => f.endsWith('_ads_all.json')); } catch(e) {}
        const adsData = adsFiles.map(f => {
            try { return JSON.parse(fs.readFileSync(PIPIADS_DIR + f, 'utf-8')); } catch(e) { return null; }
        }).filter(Boolean);

        // 合并 AppGrowing materials 目录（优先读 _all.json，无则读 _p*.json）
        let agMaterialFiles = [];
        try {
            const allFiles = fs.readdirSync(AG_MATERIALS_DIR).filter(f => f.endsWith('.json'));
            // 按竞品分组，优先 _all.json
            const byComp = {};
            allFiles.forEach(f => {
                const comp = f.replace(/_materials.*\.json$/, '');
                if (!byComp[comp] || f.endsWith('_all.json')) byComp[comp] = f;
            });
            agMaterialFiles = Object.values(byComp);
        } catch(e) {}
        const agMaterialData = agMaterialFiles.map(f => {
            try {
                const raw = JSON.parse(fs.readFileSync(AG_MATERIALS_DIR + f, 'utf-8'));
                // 适配字段：appgrowing → pipiads 格式
                const adapted = (raw.data || []).map(ad => ({
                    ad_id: String(ad.id),
                    app_name: raw.app_name || raw.competitor,
                    app_title: ad.slogan || '',
                    desc: ad.slogan || '',
                    cover: ad.media_url && ad.media_url.includes('.mp4') ? '' : (ad.media_url || ''),
                    video_url: ad.media_url || '',
                    play_count: 0,
                    digg_count: 0,
                    comment_count: 0,
                    share_count: 0,
                    put_days: parseInt(ad.days) || 0,
                    exposure: ad.exposure || '',
                    ai_analysis_tags: ad.tags || [],
                    fetch_region: [],
                    _platform: 'appgrowing',
                    _agSource: true,
                }));
                return {
                    competitor: raw.competitor,
                    platform: 'appgrowing',
                    keyword: raw.competitor,
                    total_count: raw.total_count || adapted.length,
                    fetched_count: adapted.length,
                    fetchedAt: raw.fetchedAt,
                    data: adapted,
                };
            } catch(e) { return null; }
        }).filter(Boolean);

        const allAdsData = [...adsData, ...agMaterialData];
        const adsComps = allAdsData.map(d => d.competitor || d.keyword).filter(Boolean);
        const allComps = [...new Set([...competitors, ...adsComps])];
        renderAdsPage(res, allAdsData, progress, activeComp, allComps, bots.length, page);
        return;
    } else if (pathname === '/keywords') {
        let kwData = { keyword: 'ai roleplay', data: [] };
        let hiddenDomains = [];
        try { if (fs.existsSync(SW_KEYWORD_PATH)) kwData = JSON.parse(fs.readFileSync(SW_KEYWORD_PATH, 'utf-8')); } catch(e) {}
        try { if (fs.existsSync(SW_HIDDEN_PATH)) hiddenDomains = JSON.parse(fs.readFileSync(SW_HIDDEN_PATH, 'utf-8')); } catch(e) {}
        const showHidden = parsedUrl.query.showHidden === '1';
        renderKeywordsPage(res, kwData, hiddenDomains, showHidden, progress, activeComp, competitors, bots.length);
    } else {
        renderBotsPage(res, filteredBots, page, searchQuery, progress, activeComp, competitors, bots.length);
    }
});

function getLayout(content, activeMenu, totalBots, progress, activeComp, comps, dbTotal) {
    const compOptions = comps.map(c => `<option value="${c}" ${activeComp === c ? 'selected' : ''}>${c.toUpperCase()}</option>`).join('');

    return `
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <title>谛听 | 竞品情报控制台</title>
        <style>
            :root { --primary: #7673ff; --bg: #0f111a; --sidebar: #161925; --card: #1f2233; --text: #e0e0e0; --dim: #8b8e9f; }
            body { font-family: 'Inter', system-ui, sans-serif; display: flex; flex-direction: column; margin: 0; background: var(--bg); color: var(--text); height: 100vh; overflow: hidden; }
            .sidebar { display: none; }
            .side-head { display: none; }
            .nav-group { display: flex; align-items: center; gap: 4px; flex: 1; }
            .nav-item { padding: 7px 14px; border-radius: 8px; color: var(--dim); text-decoration: none; display: flex; align-items: center; gap: 6px; font-size: 13px; transition: 0.2s; white-space: nowrap; }
            .nav-item:hover { color: #fff; background: rgba(255,255,255,0.05); }
            .nav-item.active { background: var(--primary); color: #fff; box-shadow: 0 2px 10px rgba(118,115,255,0.3); }
            .comp-filter { display: flex; align-items: center; gap: 8px; }
            .comp-filter select { background: rgba(255,255,255,0.06); color: #fff; border: 1px solid rgba(255,255,255,0.1); padding: 6px 10px; border-radius: 8px; outline: none; cursor: pointer; font-size: 13px; }
            .main { flex: 1; overflow-y: auto; padding: 32px 40px; box-sizing: border-box; }
            .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(240px, 1fr)); gap: 25px; }
            .bot-card { background: var(--card); border-radius: 20px; overflow: hidden; border: 1px solid rgba(255,255,255,0.05); position: relative; cursor: pointer; min-height: 320px; display: flex; flex-direction: column; transition: 0.3s; }
            .bot-card:hover { transform: translateY(-8px); border-color: var(--primary); }
            .welcome-pop { position: absolute; inset: 0; background: rgba(0,0,0,0.9); padding: 20px; opacity: 0; transition: 0.3s; display: flex; flex-direction: column; justify-content: center; text-align: center; font-size: 13px; z-index: 10; pointer-events: none; }
            .bot-card:hover .welcome-pop { opacity: 1; }
            .card-meta { padding: 15px; display: flex; justify-content: space-between; align-items: center; }
            .tag-badge { background: rgba(255,255,255,0.05); padding: 2px 8px; border-radius: 5px; font-size: 10px; margin: 2px; display: inline-block; color: #aaa; }
            .pagination { margin: 40px 0; display: flex; gap: 8px; justify-content: center; }
            .page-btn { padding: 10px 18px; background: var(--card); color: var(--dim); text-decoration: none; border-radius: 10px; border: 1px solid rgba(255,255,255,0.05); }
            .page-btn.active { background: var(--primary); color: white; }
            .header-bar { display: flex; justify-content: space-between; align-items: center; margin-bottom: 30px; }
            .search-box { background: var(--card); padding: 5px 5px 5px 20px; border-radius: 12px; border: 1px solid rgba(255,255,255,0.1); display: flex; align-items: center; width: 320px; }
            .search-box input { background: none; border: none; outline: none; color: #fff; flex: 1; font-size: 14px; }
            .search-box button { background: var(--primary); color: #fff; border: none; padding: 8px 20px; border-radius: 8px; cursor: pointer; font-weight: 600; }

            /* 顶部 title bar */
            .top-bar { height: 56px; background: var(--sidebar); border-bottom: 1px solid rgba(255,255,255,0.05); display: flex; align-items: center; gap: 16px; padding: 0 20px; flex-shrink: 0; }
            .top-bar-title { font-size: 16px; font-weight: 800; color: var(--primary); letter-spacing: 0.3px; white-space: nowrap; margin-right: 8px; }
            .top-bar-divider { width: 1px; height: 24px; background: rgba(255,255,255,0.08); flex-shrink: 0; }
            .top-bar-actions { display: flex; align-items: center; gap: 8px; margin-left: auto; }
            .inbox-btn { position: relative; background: none; border: none; cursor: pointer; color: var(--dim); padding: 6px; border-radius: 8px; transition: 0.2s; display: flex; align-items: center; }
            .inbox-btn:hover { background: rgba(255,255,255,0.06); color: #fff; }
            .inbox-badge { position: absolute; top: 2px; right: 2px; width: 8px; height: 8px; background: #ff6b9d; border-radius: 50%; border: 2px solid var(--sidebar); }
            .msg-pin-btn { background: none; border: none; cursor: pointer; color: #444; padding: 2px 3px; border-radius: 4px; display: flex; align-items: center; transition: 0.15s; flex-shrink: 0; }
            .msg-pin-btn:hover { background: rgba(255,255,255,0.08); color: #aaa; }
            /* 置顶 icon 颜色按类型 */
            .type-site  .msg-pin-btn.pinned { color: #00d4aa; }
            .type-comp  .msg-pin-btn.pinned { color: #ff9f43; }
            .type-ad    .msg-pin-btn.pinned { color: #54a0ff; }
            .type-vec   .msg-pin-btn.pinned { color: #ff6b9d; }
            .type-traffic .msg-pin-btn.pinned { color: #00cec9; }
            .type-weekly  .msg-pin-btn.pinned { color: #6c5ce7; }
            .type-sys   .msg-pin-btn.pinned { color: #a29bfe; }
            /* 置顶左侧边框按类型（实色） */
            .pinned-item.type-site  { border-left: 3px solid #00d4aa !important; background: rgba(0,212,170,0.05) !important; }
            .pinned-item.type-comp  { border-left: 3px solid #ff9f43 !important; background: rgba(255,159,67,0.05) !important; }
            .pinned-item.type-ad    { border-left: 3px solid #54a0ff !important; background: rgba(84,160,255,0.05) !important; }
            .pinned-item.type-vec   { border-left: 3px solid #ff6b9d !important; background: rgba(255,107,157,0.05) !important; }
            .pinned-item.type-traffic { border-left: 3px solid #00cec9 !important; background: rgba(0,206,201,0.05) !important; }
            .pinned-item.type-weekly  { border-left: 3px solid #6c5ce7 !important; background: rgba(108,92,231,0.05) !important; }
            .pinned-item.type-sys   { border-left: 3px solid #a29bfe !important; background: rgba(162,155,254,0.05) !important; }

            /* 抽屉 */
            .drawer-overlay { position: fixed; inset: 0; background: rgba(0,0,0,0.5); z-index: 100; opacity: 0; pointer-events: none; transition: opacity 0.25s; }
            .drawer-overlay.open { opacity: 1; pointer-events: all; }
            .drawer { position: fixed; top: 0; right: 0; bottom: 0; width: 840px; background: #161925; border-left: 1px solid rgba(255,255,255,0.07); z-index: 101; transform: translateX(100%); transition: transform 0.3s cubic-bezier(0.4,0,0.2,1); display: flex; flex-direction: column; }
            .drawer.open { transform: translateX(0); }
            .drawer-head { padding: 20px 24px; border-bottom: 1px solid rgba(255,255,255,0.06); display: flex; align-items: center; justify-content: space-between; flex-shrink: 0; }
            .drawer-head-title { font-size: 15px; font-weight: 700; color: #fff; }
            .drawer-close { background: none; border: none; color: var(--dim); cursor: pointer; font-size: 20px; line-height: 1; padding: 4px; border-radius: 6px; transition: 0.2s; }
            .drawer-close:hover { color: #fff; background: rgba(255,255,255,0.06); }
            .drawer-body { flex: 1; overflow-y: auto; }

            /* 站内信列表 */
            .msg-list { padding: 12px; display: flex; flex-direction: column; gap: 6px; }
            .msg-item { padding: 14px 16px; border-radius: 12px; border: 1px solid rgba(255,255,255,0.05); cursor: pointer; transition: 0.2s; background: rgba(255,255,255,0.02); }
            .msg-item:hover { background: rgba(255,255,255,0.05); border-color: rgba(118,115,255,0.3); }
            .msg-item.unread { border-left: 3px solid var(--primary); }
            .msg-item.type-site  { border-left: 3px solid #00d4aa33; }
            .msg-item.type-comp  { border-left: 3px solid #ff9f4333; }
            .msg-item.type-ad    { border-left: 3px solid #54a0ff33; }
            .msg-item.type-vec   { border-left: 3px solid #ff6b9d33; }
            .msg-item.type-traffic { border-left: 3px solid #00cec933; }
            .msg-item.type-weekly  { border-left: 3px solid #6c5ce733; }
            .msg-item.type-sys   { border-left: 3px solid #a29bfe33; }
            .msg-item.unread.type-site  { border-left: 3px solid #00d4aa; }
            .msg-item.unread.type-comp  { border-left: 3px solid #ff9f43; }
            .msg-item.unread.type-ad    { border-left: 3px solid #54a0ff; }
            .msg-item.unread.type-vec   { border-left: 3px solid #ff6b9d; }
            .msg-item.unread.type-traffic { border-left: 3px solid #00cec9; }
            .msg-item.unread.type-weekly  { border-left: 3px solid #6c5ce7; }
            .msg-item.unread.type-sys   { border-left: 3px solid #a29bfe; }
            .msg-item-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px; }
            .msg-item-subject { font-size: 13px; font-weight: 600; color: #e0e0e0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 260px; }
            .msg-item-time { font-size: 11px; color: #555; flex-shrink: 0; }
            .msg-item-preview { font-size: 12px; color: var(--dim); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
            .msg-unread-dot { width: 7px; height: 7px; border-radius: 50%; background: var(--primary); flex-shrink: 0; }

            /* 站内信详情 */
            .msg-detail { padding: 24px; display: none; flex-direction: column; height: 100%; }
            .msg-detail.show { display: flex; }
            .msg-detail-back { background: none; border: none; color: var(--dim); cursor: pointer; font-size: 13px; display: flex; align-items: center; gap: 6px; margin-bottom: 20px; padding: 6px 0; transition: 0.2s; }
            .msg-detail-back:hover { color: #fff; }
            .msg-detail-subject { font-size: 17px; font-weight: 700; color: #fff; margin-bottom: 8px; line-height: 1.4; }
            .msg-detail-meta { font-size: 11px; color: #555; margin-bottom: 20px; }
            .msg-detail-body { font-size: 13px; color: #c0c0c0; line-height: 1.8; flex: 1; overflow-y: auto; }
            .msg-detail-body h3 { color: #fff; font-size: 13px; margin: 16px 0 6px; }
            .msg-detail-body table { width: 100%; border-collapse: collapse; margin: 12px 0; }
            .msg-detail-body th { background: rgba(255,255,255,0.05); color: var(--dim); font-size: 11px; padding: 8px 10px; text-align: left; }
            .msg-detail-body td { padding: 8px 10px; border-bottom: 1px solid rgba(255,255,255,0.04); font-size: 12px; }
            .msg-detail-body .hl { color: var(--primary); font-weight: 600; }
        </style>
        <script>
            function switchComp(val) {
                const url = new URL(window.location.href);
                url.searchParams.set('comp', val);
                url.searchParams.delete('page');
                window.location.href = url.pathname + url.search;
            }

            // 站内信 — 从 /api/inbox 动态加载
            let INBOX_MESSAGES = [];

            async function loadInbox() {
                try {
                    const r = await fetch('/api/inbox');
                    INBOX_MESSAGES = await r.json();
                    renderMsgList();
                    updateBadge();
                } catch(e) {}
            }

            function openInbox() {
                document.getElementById('drawer-overlay').classList.add('open');
                document.getElementById('drawer').classList.add('open');
                showMsgList();
                loadInbox();
            }
            function closeInbox() {
                document.getElementById('drawer-overlay').classList.remove('open');
                document.getElementById('drawer').classList.remove('open');
            }
            function showMsgList() {
                document.getElementById('msg-list-view').style.display = 'block';
                document.getElementById('msg-detail-view').classList.remove('show');
                renderMsgList(); // 重绘列表，刷新已读状态
            }
            async function hideMsg(id) {
                const msg = INBOX_MESSAGES.find(m => m.id === id);
                if (!msg) return;
                if (!confirm(\`确认删除这条站内信？\n\n"\${msg.subject}"\n\n删除后不可恢复。\`)) return;
                INBOX_MESSAGES = INBOX_MESSAGES.filter(m => m.id !== id);
                updateBadge();
                showMsgList();
                await fetch('/api/inbox/delete', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({ id })
                });
            }
            async function openMsg(id) {
                const msg = INBOX_MESSAGES.find(m => m.id === id);
                if (!msg) return;
                // 标记已读
                if (msg.unread) {
                    msg.unread = false;
                    updateBadge();
                    fetch('/api/inbox', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ id }) });
                }
                document.getElementById('msg-detail-subject').textContent = msg.subject;
                document.getElementById('msg-detail-meta').textContent = msg.time;
                document.getElementById('msg-detail-body').innerHTML = msg.body;
                document.getElementById('msg-detail-remove').onclick = () => hideMsg(msg.id);
                document.getElementById('msg-list-view').style.display = 'none';
                document.getElementById('msg-detail-view').classList.add('show');
            }
            async function togglePin(e, id) {
                e.stopPropagation();
                const msg = INBOX_MESSAGES.find(m => m.id === id);
                if (!msg) return;
                const newPin = !msg.pinned;
                msg.pinned = newPin;
                if (newPin) msg.pinnedAt = Date.now(); else delete msg.pinnedAt;
                renderMsgList();
                await fetch('/api/inbox', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify(newPin ? { pin: id } : { unpin: id })
                });
            }
            function renderMsgList() {
                const list = document.getElementById('msg-list');
                if (!INBOX_MESSAGES.length) {
                    list.innerHTML = '<div style="padding:40px;text-align:center;color:#555;font-size:13px;">暂无消息</div>';
                    return;
                }
                // 置顶排最前，按置顶时间升序（先置顶的在前），其余保持原序
                const pinned = [...INBOX_MESSAGES.filter(m => m.pinned)].sort((a, b) => (a.pinnedAt || 0) - (b.pinnedAt || 0));
                const sorted = [...pinned, ...INBOX_MESSAGES.filter(m => !m.pinned)];
                list.innerHTML = sorted.map(m => {
                    const s = m.subject || '';
                    const typeClass = s.startsWith('🌐') ? 'type-site'
                        : (s.startsWith('🔍') ? 'type-comp'
                        : (s.startsWith('📡') || s.startsWith('🎬') ? 'type-ad'
                        : (s.startsWith('📊') ? 'type-traffic'
                        : (s.startsWith('📋') ? 'type-weekly'
                        : (s.startsWith('🤖') ? 'type-vec'
                        : 'type-sys')))));
                    const pinBtn = m.pinned
                        ? \`<button class="msg-pin-btn pinned" onclick="togglePin(event,\${m.id})" title="取消置顶">
                            <svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor"><path d="M16 12V4h1V2H7v2h1v8l-2 2v2h5v6h2v-6h5v-2l-2-2z"/></svg>
                           </button>\`
                        : \`<button class="msg-pin-btn" onclick="togglePin(event,\${m.id})" title="置顶">
                            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M16 12V4h1V2H7v2h1v8l-2 2v2h5v6h2v-6h5v-2l-2-2z"/></svg>
                           </button>\`;
                    return \`
                    <div class="msg-item \${typeClass} \${m.unread ? 'unread' : ''} \${m.pinned ? 'pinned-item' : ''}" onclick="openMsg(\${m.id})">
                        <div class="msg-item-header">
                            <span class="msg-item-subject">\${m.subject}</span>
                            <div style="display:flex;align-items:center;gap:4px;">
                                \${pinBtn}
                                \${m.unread ? '<div class="msg-unread-dot"></div>' : ''}
                                <span class="msg-item-time">\${m.time.slice(5)}</span>
                            </div>
                        </div>
                        <div class="msg-item-preview">\${m.preview}</div>
                    </div>\`;
                }).join('');
            }
            function updateBadge() {
                const unread = INBOX_MESSAGES.filter(m => m.unread).length;
                const badge = document.getElementById('inbox-badge');
                if (badge) badge.style.display = unread > 0 ? 'block' : 'none';
            }
            window.addEventListener('DOMContentLoaded', function() {
                loadInbox();
            });
        </script>
    </head>
    <body>
        <!-- 抽屉遮罩 -->
        <div class="drawer-overlay" id="drawer-overlay" onclick="closeInbox()"></div>
        <!-- 站内信抽屉 -->
        <div class="drawer" id="drawer">
            <div class="drawer-head">
                <span class="drawer-head-title">📬 站内信</span>
                <button class="drawer-close" onclick="closeInbox()">×</button>
            </div>
            <div class="drawer-body">
                <!-- 列表视图 -->
                <div id="msg-list-view">
                    <div class="msg-list" id="msg-list"></div>
                </div>
                <!-- 详情视图 -->
                <div class="msg-detail" id="msg-detail-view">
                    <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:20px;">
                        <button class="msg-detail-back" onclick="showMsgList()" style="margin-bottom:0;">← 返回列表</button>
                        <button id="msg-detail-remove" style="background:none;border:1px solid rgba(255,255,255,0.08);color:#555;cursor:pointer;font-size:12px;padding:5px 12px;border-radius:8px;transition:0.2s;display:flex;align-items:center;gap:5px;"
                            onmouseover="this.style.color='#ff6b9d';this.style.borderColor='rgba(255,107,157,0.3)'"
                            onmouseout="this.style.color='#555';this.style.borderColor='rgba(255,255,255,0.08)'">
                            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6M14 11v6"/><path d="M9 6V4h6v2"/></svg>
                            移除
                        </button>
                    </div>
                    <div class="msg-detail-subject" id="msg-detail-subject"></div>
                    <div class="msg-detail-meta" id="msg-detail-meta"></div>
                    <div class="msg-detail-body" id="msg-detail-body"></div>
                </div>
            </div>
        </div>

        <div class="top-bar">
            <span class="top-bar-title">谛听</span>
            <div class="top-bar-divider"></div>
            <div class="nav-group">
                <a href="/dashboard" class="nav-item ${activeMenu === 'dashboard' ? 'active' : ''}">📊 数据看板</a>
                <a href="/keywords" class="nav-item ${activeMenu === 'keywords' ? 'active' : ''}">🔍 竞品网站</a>
                <a href="/?comp=${activeComp}" class="nav-item ${activeMenu === 'bots' ? 'active' : ''}">🤖 Bot 资源库</a>
                <a href="/tags?comp=${activeComp}" class="nav-item ${activeMenu === 'tags' ? 'active' : ''}">🏷️ Tag 聚合</a>
                <a href="/universe" class="nav-item ${activeMenu === 'universe' ? 'active' : ''}">🌌 向量图</a>
                <a href="/adboard" class="nav-item ${activeMenu === 'adboard' ? 'active' : ''}">📡 投放看板</a>
                <a href="/ads" class="nav-item ${activeMenu === 'ads' ? 'active' : ''}">📺 投放素材库</a>
            </div>
            <div class="top-bar-actions">
                ${(activeMenu !== 'dashboard' && activeMenu !== 'keywords') ? `<div class="comp-filter">
                    <select id="compSelector" onchange="switchComp(this.value)">
                        ${compOptions}
                    </select>
                </div>
                <div class="top-bar-divider"></div>` : ''}
                <span style="font-size:11px;color:#333;">${dbTotal} bots</span>
                <button class="inbox-btn" onclick="openInbox()" title="站内信">
                    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
                        <path d="M4 4h16c1.1 0 2 .9 2 2v12c0 1.1-.9 2-2 2H4c-1.1 0-2-.9-2-2V6c0-1.1.9-2 2-2z"/>
                        <polyline points="22,6 12,13 2,6"/>
                    </svg>
                    <span id="inbox-badge" class="inbox-badge" style="display:none;"></span>
                </button>
            </div>
        </div>
        <div class="main">${content}</div>
    </body>
    </html>`;
}

function renderBotsPage(res, bots, page, searchQuery, progress, activeComp, comps, dbTotal) {
    const total = bots.length;
    const pagedBots = bots.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);
    
    const gridHtml = pagedBots.map(b => `
        <div class="bot-card" onclick="window.open('${b.url}', '_blank')">
            <div class="welcome-pop">
                <div style="color:var(--primary); font-weight:800; margin-bottom:10px;">GREETING</div>
                <i>"${b.greeting || '人设背景同步中...'}"</i>
                <div style="margin-top:14px; padding-top:12px; border-top:1px solid rgba(255,255,255,0.1); font-size:11px; color:rgba(255,255,255,0.4);">
                    入库时间：${b.indexedAt || '—'}
                </div>
            </div>
            <img src="${b.avatar}" style="width:100%; height:180px; object-fit:cover;" onerror="this.src='https://via.placeholder.com/300x200'">
            <div class="card-meta">
                <strong style="color:white; font-size:14px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; max-width:130px;">${b.name}</strong>
                <span style="color:var(--primary); font-weight:bold; font-size:11px;">${b.chatCount}</span>
            </div>
            <div style="padding: 0 15px 15px; flex:1; display:flex; flex-direction:column;">
                <p style="font-size:11px; color:var(--dim); height:32px; overflow:hidden; margin:0 0 10px 0;">${b.subtitle || '-'}</p>
                <div style="margin-top:auto;">
                    ${(b.tags || []).slice(0,3).map(t => `<span class="tag-badge">${t}</span>`).join('')}
                </div>
            </div>
        </div>`).join('');

    let pagination = '';
    const lastPage = Math.ceil(total / PAGE_SIZE);
    for(let i=Math.max(1, page-2); i<=Math.min(lastPage, page+5); i++) {
        pagination += `<a href="/?page=${i}&comp=${activeComp}&q=${searchQuery}" class="page-btn ${i === page ? 'active' : ''}">${i}</a>`;
    }

    const body = `
        <div class="header-bar">
            <h1>资源展示 (${total})</h1>
            <form class="search-box" action="/">
                <input type="hidden" name="comp" value="${activeComp}">
                <input type="text" name="q" placeholder="输入名称搜索..." value="${searchQuery}">
                <button type="submit">搜索</button>
            </form>
        </div>
        <div class="grid">${gridHtml}</div>
        <div class="pagination">${pagination}</div>
    `;
    res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
    res.end(getLayout(body, 'bots', total, progress, activeComp, comps, dbTotal));
}

function renderTagsPage(res, bots, progress, activeComp, comps, dbTotal) {
    const tagMap = new Map();
    bots.forEach(b => { (b.tags || []).forEach(t => tagMap.set(t, (tagMap.get(t) || 0) + 1)); });
    const sorted = Array.from(tagMap.entries()).sort((a,b) => b[1] - a[1]);
    const tagsHtml = sorted.map(([tag, count]) => `
        <div style="background:var(--card); padding:20px; border-radius:15px; display:flex; justify-content:space-between; align-items:center; border-left:4px solid var(--primary);">
            <strong style="color:white;"># ${tag}</strong>
            <span style="background:rgba(255,255,255,0.05); padding:4px 12px; border-radius:20px; font-size:12px; color:var(--primary); font-weight:bold;">${count}</span>
        </div>`).join('');
    res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
    res.end(getLayout(`<h1>竞品标签分布 (${sorted.length})</h1><div style="display:grid; grid-template-columns:repeat(auto-fill, minmax(200px, 1fr)); gap:20px;">${tagsHtml}</div>`, 'tags', bots.length, progress, activeComp, comps, dbTotal));
}

function renderMarketPage(res, data, progress, activeComp, comps, dbTotal) {
    const items = data.records || [];
    const rows = items.map(r => `<div style="background:var(--card); padding:20px; border-radius:15px; margin-bottom:10px; display:flex; justify-content:space-between; border:1px solid rgba(255,255,255,0.05);"><strong>${r.domain}</strong><div style="display:flex; gap:30px;"><span>${r.share}</span><span style="color:#00c853">${r.change}</span></div></div>`).join('');
    res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
    res.end(getLayout(`<h1>全球市场大盘</h1>${rows}`, 'market', 0, progress, activeComp, comps, dbTotal));
}

function renderKeywordsPage(res, kwData, hiddenDomains, showHidden, progress, activeComp, comps, dbTotal) {
    const allItems = kwData.data || [];
    const keyword = kwData.keyword || 'ai roleplay';
    const period = kwData.period || '';
    const fetchedAt = kwData.fetchedAt || '';
    const hiddenSet = new Set(hiddenDomains);

    // 加载 app traffic 数据，建立 domain → installs 映射
    const trafficMap = {};
    try {
        const trafficDir = '/Users/cuishijie/delete/golden-heart/app_traffic/';
        if (fs.existsSync(trafficDir)) {
            fs.readdirSync(trafficDir).filter(f => f.endsWith('_traffic.json')).forEach(fname => {
                try {
                    const t = JSON.parse(fs.readFileSync(trafficDir + fname, 'utf-8'));
                    const domain = t.domain;
                    if (!domain) return;
                    const gp = t.google_play || {};
                    const ios = t.app_store || {};
                    trafficMap[domain] = {
                        gp_installs: gp.installs || null,
                        gp_rating: gp.rating || null,
                        ios_rating: ios.rating ? ios.rating.toFixed(1) : null,
                        ios_rating_count: ios.rating_count || 0,
                    };
                } catch(e) {}
            });
        }
    } catch(e) {}

    const visibleItems = showHidden ? allItems : allItems.filter(i => !hiddenSet.has(i.domain));
    const hiddenCount = allItems.filter(i => hiddenSet.has(i.domain)).length;

    const rows = visibleItems.map(item => {
        const isHidden = hiddenSet.has(item.domain);
        const changeVal = item.change;
        const changeStr = changeVal !== null && changeVal !== undefined
            ? (changeVal >= 0 ? `<span style="color:#00c853">▲ ${changeVal.toFixed(1)}%</span>` : `<span style="color:#ff5252">▼ ${Math.abs(changeVal).toFixed(1)}%</span>`)
            : '<span style="color:#666">—</span>';
        const serpBadges = (item.serpFeatures || []).map(f => `<span style="background:rgba(118,115,255,0.15);color:var(--primary);padding:2px 7px;border-radius:4px;font-size:10px;margin:1px;">${f}</span>`).join('');
        const favicon = item.favicon ? `<img src="${item.favicon}" style="width:16px;height:16px;margin-right:8px;vertical-align:middle;border-radius:3px;" onerror="this.style.display='none'">` : '';
        const rowStyle = isHidden ? 'opacity:0.4;background:rgba(255,0,0,0.03);' : '';
        const hideBtn = isHidden
            ? `<button onclick="toggleHide('${item.domain}', true)" style="background:rgba(0,200,83,0.15);color:#00c853;border:1px solid rgba(0,200,83,0.3);padding:3px 10px;border-radius:6px;cursor:pointer;font-size:11px;">恢复</button>`
            : `<button onclick="toggleHide('${item.domain}', false)" style="background:rgba(255,82,82,0.1);color:#ff5252;border:1px solid rgba(255,82,82,0.2);padding:3px 10px;border-radius:6px;cursor:pointer;font-size:11px;">隐藏</button>`;
        const viewBtn = `<button onclick="openSiteDrawer('${item.domain}')" style="background:rgba(118,115,255,0.15);color:#a0a0ff;border:1px solid rgba(118,115,255,0.3);padding:3px 10px;border-radius:6px;cursor:pointer;font-size:11px;margin-right:6px;">查看</button>`;

        // App 流量数据
        const traf = trafficMap[item.domain] || {};
        let appCell = '<span style="color:#555;">—</span>';
        if (traf.gp_installs || traf.ios_rating) {
            const parts = [];
            if (traf.gp_installs) parts.push(`<span title="Google Play 安装量" style="display:inline-flex;align-items:center;gap:3px;font-size:11px;color:#ccc;">
                <img src="https://www.google.com/favicon.ico" style="width:11px;height:11px;border-radius:2px;"> ${traf.gp_installs}</span>`);
            if (traf.ios_rating) parts.push(`<span title="App Store 评分" style="display:inline-flex;align-items:center;gap:3px;font-size:11px;color:#ccc;">
                <span style="color:#007aff;font-size:10px;">★</span> ${traf.ios_rating}</span>`);
            appCell = parts.join('<span style="color:#333;margin:0 4px;">·</span>');
        }

        return `<tr style="border-bottom:1px solid rgba(255,255,255,0.04);${rowStyle}">
            <td style="padding:12px 10px;color:var(--dim);font-size:13px;width:40px;">${item.rank}</td>
            <td style="padding:12px 10px;">
                ${favicon}<a href="https://${item.domain}" target="_blank" style="color:${isHidden?'#555':'white'};text-decoration:none;font-weight:500;">${item.domain}</a>
                <div style="font-size:10px;color:#555;margin-top:3px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:280px;">${item.topUrl || ''}</div>
            </td>
            <td style="padding:12px 10px;color:var(--primary);font-weight:bold;">${(item.clicks || 0).toLocaleString()}</td>
            <td style="padding:12px 10px;color:#aaa;">${item.share}%</td>
            <td style="padding:12px 10px;">${changeStr}</td>
            <td style="padding:12px 10px;">${appCell}</td>
            <td style="padding:12px 10px;">${serpBadges}</td>
            <td style="padding:12px 10px;white-space:nowrap;">${viewBtn}${hideBtn}</td>
        </tr>`;
    }).join('');

    const toggleHiddenUrl = showHidden ? '/keywords' : '/keywords?showHidden=1';
    const toggleHiddenLabel = showHidden ? `▲ 收起已隐藏` : `👁 显示已隐藏 (${hiddenCount})`;

    const body = `
        <!-- 站点详情抽屉 -->
        <div id="site-overlay" style="position:fixed;inset:0;background:rgba(0,0,0,0.5);z-index:100;opacity:0;pointer-events:none;transition:opacity 0.25s;"></div>
        <div id="site-drawer" style="position:fixed;top:0;right:0;bottom:0;width:840px;background:#161925;border-left:1px solid rgba(255,255,255,0.07);z-index:101;transform:translateX(100%);transition:transform 0.3s cubic-bezier(0.4,0,0.2,1);display:flex;flex-direction:column;">
            <!-- 顶部操作栏 -->
            <div style="padding:20px 24px 16px;border-bottom:1px solid rgba(255,255,255,0.06);display:flex;align-items:center;gap:12px;flex-shrink:0;">
                <button disabled style="background:rgba(118,115,255,0.1);color:#666;border:1px solid rgba(118,115,255,0.2);padding:8px 18px;border-radius:10px;font-size:13px;font-weight:600;cursor:not-allowed;opacity:0.5;">🧠 构建内容画像</button>
                <div style="flex:1;"></div>
                <span id="site-drawer-domain" style="font-size:13px;color:#8b8e9f;"></span>
                <button onclick="closeSiteDrawer()" style="background:none;border:none;color:#8b8e9f;cursor:pointer;font-size:20px;padding:4px;border-radius:6px;line-height:1;">×</button>
            </div>
            <!-- 内容区 -->
            <div id="site-drawer-body" style="flex:1;overflow-y:auto;padding:24px;">
                <div style="display:flex;align-items:center;justify-content:center;height:200px;color:#555;">点击「查看」加载数据...</div>
            </div>
        </div>

        <script>
        function openSiteDrawer(domain) {
            document.getElementById('site-drawer-domain').textContent = domain;
            document.getElementById('site-overlay').style.opacity = '1';
            document.getElementById('site-overlay').style.pointerEvents = 'auto';
            document.getElementById('site-drawer').style.transform = 'translateX(0)';
            loadSiteInfo(domain);
        }
        function closeSiteDrawer() {
            document.getElementById('site-overlay').style.opacity = '0';
            document.getElementById('site-overlay').style.pointerEvents = 'none';
            document.getElementById('site-drawer').style.transform = 'translateX(100%)';
        }
        document.getElementById('site-overlay').addEventListener('click', closeSiteDrawer);

        async function loadSiteInfo(domain) {
            const body = document.getElementById('site-drawer-body');
            body.innerHTML = \`<div style="display:flex;align-items:center;justify-content:center;height:200px;color:#555;gap:12px;">
                <span style="display:inline-block;animation:spin 1.2s linear infinite;font-size:20px;">⟳</span>
                <span>AI 分析中，首次约 30 秒...</span>
            </div>\`;

            try {
                const d = await fetch('/api/site-info', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({ domain })
                }).then(r => r.json());

                renderSiteDrawer(body, domain, d);
            } catch(e) {
                body.innerHTML = \`<div style="color:#ff6b6b;padding:20px;">加载失败: \${e.message}</div>\`;
            }
        }

        function renderSiteDrawer(container, domain, d) {
            const cached = d.cached ? \`<span style="font-size:10px;color:#555;margin-left:8px;">缓存 · \${d.analyzed_at||''} <button onclick="refreshSiteInfo('\${domain}')" style="background:none;border:none;color:#7673ff;cursor:pointer;font-size:10px;padding:0;margin-left:4px;">刷新</button></span>\` : \`<span style="font-size:10px;color:#00d4aa;margin-left:8px;">刚刚分析</span>\`;

            const tagsHtml = (d.tags||[]).map(t =>
                \`<span style="background:rgba(118,115,255,0.12);border:1px solid rgba(118,115,255,0.2);border-radius:20px;padding:3px 10px;font-size:11px;color:#a0a0ff;">\${t}</span>\`
            ).join('');

            const featuresHtml = (d.core_features||[]).map(f =>
                \`<div style="display:flex;align-items:flex-start;gap:8px;margin-bottom:6px;"><span style="color:#7673ff;flex-shrink:0;">▸</span><span style="color:#ccc;font-size:13px;">\${f}</span></div>\`
            ).join('');

            const postsHtml = (d.reddit_posts||[]).slice(0,8).map(p => \`
                <div style="padding:9px 0;border-bottom:1px solid rgba(255,255,255,0.04);">
                    <a href="\${p.permalink||'#'}" target="_blank" style="color:#a0a0ff;font-size:12px;text-decoration:none;line-height:1.5;">\${p.title||''}</a>
                    <div style="margin-top:3px;font-size:11px;color:#555;">r/\${p.subreddit||''} · ↑\${p.score||0} · 💬\${p.num_comments||0} · \${p.created_at||''}</div>
                </div>
            \`).join('') || '<div style="color:#555;font-size:13px;padding:12px 0;">暂无相关社区讨论</div>';

            container.innerHTML = \`
                <!-- 基本信息 -->
                <div style="display:flex;align-items:center;gap:12px;margin-bottom:16px;">
                    \${d.favicon ? \`<img src="\${d.favicon}" style="width:36px;height:36px;border-radius:10px;object-fit:cover;" onerror="this.style.display='none'">\` : ''}
                    <div style="flex:1;min-width:0;">
                        <div style="display:flex;align-items:center;gap:8px;">
                            <a href="https://\${domain}" target="_blank" style="font-size:13px;color:#555;text-decoration:none;">\${domain} ↗</a>
                            \${cached}
                        </div>
                    </div>
                </div>

                \${tagsHtml ? \`<div style="display:flex;flex-wrap:wrap;gap:6px;margin-bottom:16px;">\${tagsHtml}</div>\` : ''}

                <!-- 产品定位 -->
                <div style="background:rgba(118,115,255,0.08);border:1px solid rgba(118,115,255,0.15);border-radius:12px;padding:14px;margin-bottom:16px;">
                    <div style="font-size:10px;color:#7673ff;text-transform:uppercase;letter-spacing:1px;font-weight:600;margin-bottom:6px;">🎯 产品定位</div>
                    <div style="font-size:15px;font-weight:700;color:#e0e0e0;">\${d.positioning||'—'}</div>
                </div>

                <!-- AI 介绍 -->
                <div style="background:rgba(255,255,255,0.03);border-radius:12px;padding:16px;margin-bottom:16px;">
                    <div style="font-size:10px;color:#8b8e9f;text-transform:uppercase;letter-spacing:1px;font-weight:600;margin-bottom:10px;">📋 产品介绍</div>
                    <p style="color:#ccc;font-size:13px;line-height:1.8;margin:0 0 12px;">\${d.summary||'—'}</p>
                    \${d.target_users ? \`<div style="font-size:12px;color:#8b8e9f;">👥 目标用户：<span style="color:#ccc;">\${d.target_users}</span></div>\` : ''}
                </div>

                <!-- 核心功能 -->
                \${featuresHtml ? \`<div style="background:rgba(255,255,255,0.03);border-radius:12px;padding:16px;margin-bottom:16px;">
                    <div style="font-size:10px;color:#8b8e9f;text-transform:uppercase;letter-spacing:1px;font-weight:600;margin-bottom:10px;">⚡ 核心功能</div>
                    \${featuresHtml}
                </div>\` : ''}

                <!-- 差异化 -->
                \${d.differentiators ? \`<div style="background:rgba(0,212,170,0.06);border:1px solid rgba(0,212,170,0.15);border-radius:12px;padding:14px;margin-bottom:16px;">
                    <div style="font-size:10px;color:#00d4aa;text-transform:uppercase;letter-spacing:1px;font-weight:600;margin-bottom:6px;">🔍 vs emochi 差异点</div>
                    <div style="font-size:13px;color:#ccc;line-height:1.6;">\${d.differentiators}</div>
                </div>\` : ''}

                <!-- 社群讨论 AI 分析 -->
                \${d.reddit_analysis ? \`<div style="background:rgba(255,159,67,0.06);border:1px solid rgba(255,159,67,0.15);border-radius:12px;padding:14px;margin-bottom:16px;">
                    <div style="font-size:10px;color:#ff9f43;text-transform:uppercase;letter-spacing:1px;font-weight:600;margin-bottom:8px;">💬 社群讨论 AI 分析 <span style="font-weight:400;color:#555;">（基于 \${d.reddit_total||0} 条）</span></div>
                    <div style="font-size:13px;color:#ccc;line-height:1.8;">\${d.reddit_analysis}</div>
                </div>\` : ''}

                <!-- 社群讨论帖列表 -->
                <div style="margin-bottom:8px;">
                    <div style="font-size:10px;color:#8b8e9f;text-transform:uppercase;letter-spacing:1px;font-weight:600;margin-bottom:12px;">💬 社群讨论（热度 Top 8）</div>
                    \${postsHtml}
                </div>

                \${d.raw_error ? \`<div style="color:#ff6b6b;font-size:11px;margin-top:8px;">⚠️ 网站抓取: \${d.raw_error}</div>\` : ''}
            \`;
        }

        function refreshSiteInfo(domain) {
            const body = document.getElementById('site-drawer-body');
            body.innerHTML = \`<div style="display:flex;align-items:center;justify-content:center;height:200px;color:#555;gap:12px;"><span style="display:inline-block;animation:spin 1.2s linear infinite;font-size:20px;">⟳</span> 重新分析中...</div>\`;
            fetch('/api/site-info', { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({ domain, force: true }) })
                .then(r => r.json())
                .then(d => renderSiteDrawer(body, domain, d));
        }
        </script>

        <script>
        function toggleHide(domain, restore) {
            fetch('/api/keyword/hide', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({ domain, restore })
            }).then(() => location.reload());
        }
        </script>
        <div style="margin-bottom:20px;display:flex;justify-content:space-between;align-items:center;">
            <div style="color:var(--dim);font-size:13px;">关键词: <span style="color:var(--primary);font-weight:bold;">"${keyword}"</span> &nbsp;|&nbsp; 周期: ${period} &nbsp;|&nbsp; 更新: ${fetchedAt}</div>
            <div style="display:flex;gap:10px;align-items:center;">
                <a href="${toggleHiddenUrl}" style="background:rgba(255,255,255,0.05);color:var(--dim);border:1px solid rgba(255,255,255,0.08);padding:8px 16px;border-radius:10px;text-decoration:none;font-size:13px;">${toggleHiddenLabel}</a>
            </div>
        </div>
        <div style="background:var(--card);border-radius:16px;overflow:hidden;border:1px solid rgba(255,255,255,0.05);">
            <table style="width:100%;border-collapse:collapse;">
                <thead>
                    <tr style="background:rgba(255,255,255,0.03);border-bottom:1px solid rgba(255,255,255,0.08);">
                        <th style="padding:14px 10px;text-align:left;color:var(--dim);font-size:11px;letter-spacing:1px;">排名</th>
                        <th style="padding:14px 10px;text-align:left;color:var(--dim);font-size:11px;letter-spacing:1px;">域名</th>
                        <th style="padding:14px 10px;text-align:left;color:var(--dim);font-size:11px;letter-spacing:1px;">点击量</th>
                        <th style="padding:14px 10px;text-align:left;color:var(--dim);font-size:11px;letter-spacing:1px;">份额</th>
                        <th style="padding:14px 10px;text-align:left;color:var(--dim);font-size:11px;letter-spacing:1px;">环比变化</th>
                        <th style="padding:14px 10px;text-align:left;color:var(--dim);font-size:11px;letter-spacing:1px;">App 流量</th>
                        <th style="padding:14px 10px;text-align:left;color:var(--dim);font-size:11px;letter-spacing:1px;">SERP 特征</th>
                        <th style="padding:14px 10px;text-align:left;color:var(--dim);font-size:11px;letter-spacing:1px;">操作</th>
                    </tr>
                </thead>
                <tbody>${rows}</tbody>
            </table>
        </div>
    `;
    res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
    res.end(getLayout(body, 'keywords', visibleItems.length, progress, activeComp, comps, dbTotal));
}

const ADS_PAGE_SIZE = 60;

function renderAdsPage(res, adsData, progress, activeComp, comps, dbTotal, page) {
    page = parseInt(page) || 1;
    // 竞品过滤
    const filteredAdsData = activeComp === 'all' ? adsData : adsData.filter(d => (d.competitor || d.keyword) === activeComp);
    const allAds = filteredAdsData.flatMap(d => (d.data || []).map(ad => ({...ad, _source: d.competitor || d.keyword, _platform: d.platform || 'tiktok', _total: d.total_count, _fetchedAt: d.fetchedAt})));

    // AppGrowing 按曝光排序，TikTok 按播放量排序
    allAds.sort((a, b) => {
        const expA = a._agSource ? parseFloat(String(a.exposure||'0').replace(/[KkMm]/,'')) * (/[Mm]/.test(String(a.exposure||'')) ? 1e6 : /[Kk]/.test(String(a.exposure||'')) ? 1e3 : 1) : (a.play_count || 0);
        const expB = b._agSource ? parseFloat(String(b.exposure||'0').replace(/[KkMm]/,'')) * (/[Mm]/.test(String(b.exposure||'')) ? 1e6 : /[Kk]/.test(String(b.exposure||'')) ? 1e3 : 1) : (b.play_count || 0);
        return expB - expA;
    });

    const total = allAds.length;
    const totalPages = Math.max(1, Math.ceil(total / ADS_PAGE_SIZE));
    page = Math.min(Math.max(1, page), totalPages);
    const pagedAds = allAds.slice((page - 1) * ADS_PAGE_SIZE, page * ADS_PAGE_SIZE);

    const summaryData = activeComp === 'all' ? adsData : filteredAdsData;

    const cards = pagedAds.map(ad => {
        const dateRaw = ad.ad_create_time;
        let date = '-';
        if (dateRaw) {
            const ts = typeof dateRaw === 'number' ? new Date(dateRaw * 1000) : new Date(dateRaw);
            date = isNaN(ts) ? String(dateRaw) : ts.toLocaleDateString('zh-CN');
        }
        const fetchRegion = ad.fetch_region;
        const regions = Array.isArray(fetchRegion) ? fetchRegion.join(', ') : (fetchRegion || '-');
        const hook = ad.ai_analysis_main_hook && ad.ai_analysis_main_hook !== 'null' ? `<div style="margin-top:8px;padding:8px 10px;background:rgba(118,115,255,0.1);border-left:3px solid var(--primary);border-radius:0 8px 8px 0;font-size:11px;color:#c0b8ff;font-style:italic;">"${ad.ai_analysis_main_hook}"</div>` : '';
        const tags = (ad.ai_analysis_tags || []).map(t => `<span style="background:rgba(255,255,255,0.05);padding:2px 7px;border-radius:4px;font-size:10px;color:#888;margin:2px;">${t}</span>`).join('');

        const isAG = ad._agSource;
        const platformBadge = isAG ? '📊 AppGrowing' : (ad._platform === 'tiktok' ? '🎵 TikTok' : ad._platform);
        const platformColor = isAG ? 'rgba(0,206,201,0.85)' : 'rgba(255,82,82,0.85)';
        const isVideo = ad.video_url && ad.video_url.includes('.mp4');
        const coverUrl = ad.cover || (isAG ? '' : ad.cover) || '';
        const adIdx = allAds.indexOf(ad);

        // 封面图：有 cover 用 cover，没有且是视频则用视频 poster
        const thumbEl = coverUrl
            ? `<img src="${coverUrl}" style="width:100%;height:180px;object-fit:cover;" onerror="this.src='';this.style.background='#1a1d2e'">`
            : isVideo
                ? `<video src="${ad.video_url}" style="width:100%;height:180px;object-fit:cover;" muted preload="metadata" poster=""></video>`
                : `<div style="width:100%;height:180px;background:#1a1d2e;display:flex;align-items:center;justify-content:center;color:#444;font-size:28px;">🖼</div>`;

        const statsRow = isAG
            ? `<span>📆 投放${ad.put_days || 0}天</span><span>👁 ${ad.exposure || '-'}</span>`
            : `<span>▶ ${(ad.play_count || 0).toLocaleString()}</span><span>❤️ ${(ad.digg_count || 0).toLocaleString()}</span><span>💬 ${(ad.comment_count || 0).toLocaleString()}</span><span>🔁 ${(ad.share_count || 0).toLocaleString()}</span>`;

        const modalData = JSON.stringify({
            videoUrl: ad.video_url || '',
            cover: coverUrl,
            isVideo,
            desc: ad.desc || ad.app_title || ad.slogan || '',
            tags: (ad.ai_analysis_tags || ad.tags || []).join(', '),
            days: ad.put_days || 0,
            exposure: ad.exposure || '',
            play: ad.play_count || 0,
        }).replace(/"/g, '&quot;');

        return `<div style="background:var(--card);border-radius:16px;overflow:hidden;border:1px solid rgba(255,255,255,0.05);display:flex;flex-direction:column;transition:0.3s;cursor:pointer;" onclick="openAdModal(this)" data-ad="${modalData}" onmouseover="this.style.borderColor='var(--primary)'" onmouseout="this.style.borderColor='rgba(255,255,255,0.05)'">
            <div style="position:relative;">
                ${thumbEl}
                <div style="position:absolute;top:8px;left:8px;background:${platformColor};padding:2px 8px;border-radius:6px;font-size:10px;color:#fff;font-weight:bold;">${platformBadge}</div>
                ${isVideo ? `<div style="position:absolute;inset:0;display:flex;align-items:center;justify-content:center;pointer-events:none;"><div style="width:44px;height:44px;background:rgba(0,0,0,0.55);border-radius:50%;display:flex;align-items:center;justify-content:center;"><svg width="18" height="18" viewBox="0 0 24 24" fill="white"><path d="M8 5v14l11-7z"/></svg></div></div>` : ''}
            </div>
            <div style="padding:12px;flex:1;display:flex;flex-direction:column;gap:6px;">
                <div style="font-size:12px;color:var(--primary);font-weight:600;">${ad.app_name || ad._source}</div>
                <div style="font-size:12px;color:#ccc;overflow:hidden;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;">${ad.desc || ad.app_title || ad.slogan || '-'}</div>
                ${hook}
                <div style="display:flex;gap:12px;font-size:11px;color:var(--dim);margin-top:4px;flex-wrap:wrap;">
                    ${statsRow}
                </div>
                <div style="display:flex;gap:8px;font-size:10px;color:#555;flex-wrap:wrap;">
                    <span>🗓 ${date}</span>
                    <span>📍 ${regions}</span>
                    ${!isAG && ad.min_cpm ? `<span>💰 CPM $${ad.min_cpm}</span>` : ''}
                    ${ad.button_text ? `<span style="color:var(--primary);">CTA: ${ad.button_text}</span>` : ''}
                </div>
                ${tags ? `<div style="margin-top:4px;">${tags}</div>` : ''}
            </div>
        </div>`;
    }).join('');

    const body = `
        <!-- 素材预览弹窗 -->
        <div id="ad-modal-overlay" onclick="closeAdModal()" style="display:none;position:fixed;inset:0;background:rgba(0,0,0,0.8);z-index:200;backdrop-filter:blur(4px);"></div>
        <div id="ad-modal" style="display:none;position:fixed;top:50%;left:50%;transform:translate(-50%,-50%);z-index:201;width:min(640px,92vw);max-height:90vh;background:#161925;border-radius:20px;border:1px solid rgba(255,255,255,0.08);overflow:hidden;flex-direction:column;">
            <div id="ad-modal-media" style="position:relative;background:#000;max-height:55vh;overflow:hidden;flex-shrink:0;"></div>
            <div style="padding:20px;overflow-y:auto;">
                <div id="ad-modal-desc" style="font-size:13px;color:#e0e0e0;line-height:1.7;margin-bottom:12px;"></div>
                <div id="ad-modal-tags" style="margin-bottom:12px;"></div>
                <div id="ad-modal-stats" style="font-size:11px;color:#666;display:flex;gap:16px;flex-wrap:wrap;margin-bottom:16px;"></div>
                <div style="display:flex;gap:10px;">
                    <a id="ad-modal-link" href="#" target="_blank" style="flex:1;display:block;text-align:center;background:var(--primary);color:#fff;padding:10px;border-radius:10px;text-decoration:none;font-size:13px;font-weight:600;">▶ 打开原始素材</a>
                    <button onclick="closeAdModal()" style="padding:10px 16px;background:rgba(255,255,255,0.06);border:none;color:#aaa;border-radius:10px;cursor:pointer;font-size:13px;">关闭</button>
                </div>
            </div>
        </div>
        <script>
        function openAdModal(card) {
            var raw = card.getAttribute('data-ad');
            var ad;
            try { ad = JSON.parse(raw.replace(/&quot;/g, '"')); } catch(e) { return; }

            var mediaEl = document.getElementById('ad-modal-media');
            if (ad.isVideo && ad.videoUrl) {
                mediaEl.innerHTML = '<video src="' + ad.videoUrl + '" controls autoplay muted style="width:100%;max-height:55vh;display:block;" playsinline></video>';
            } else if (ad.cover) {
                mediaEl.innerHTML = '<img src="' + ad.cover + '" style="width:100%;max-height:55vh;object-fit:contain;display:block;">';
            } else if (ad.videoUrl) {
                mediaEl.innerHTML = '<video src="' + ad.videoUrl + '" controls autoplay muted style="width:100%;max-height:55vh;display:block;" playsinline></video>';
            } else {
                mediaEl.innerHTML = '<div style="height:120px;display:flex;align-items:center;justify-content:center;color:#444;font-size:32px;">🖼</div>';
            }

            document.getElementById('ad-modal-desc').textContent = ad.desc || '-';
            document.getElementById('ad-modal-tags').innerHTML = ad.tags ? ad.tags.split(',').map(function(t){ return t.trim() ? '<span style="background:rgba(255,255,255,0.05);padding:2px 8px;border-radius:4px;font-size:11px;color:#888;margin:2px;display:inline-block;">' + t.trim() + '</span>' : ''; }).join('') : '';
            var stats = [];
            if (ad.days) stats.push('📆 投放' + ad.days + '天');
            if (ad.exposure) stats.push('👁 ' + ad.exposure);
            if (ad.play) stats.push('▶ ' + Number(ad.play).toLocaleString());
            document.getElementById('ad-modal-stats').textContent = stats.join('  ');
            document.getElementById('ad-modal-link').href = ad.videoUrl || '#';

            document.getElementById('ad-modal-overlay').style.display = 'block';
            var modal = document.getElementById('ad-modal');
            modal.style.display = 'flex';
        }
        function closeAdModal() {
            document.getElementById('ad-modal-overlay').style.display = 'none';
            document.getElementById('ad-modal').style.display = 'none';
            var v = document.querySelector('#ad-modal video');
            if (v) { v.pause(); v.src = ''; }
        }
        document.addEventListener('keydown', function(e){ if(e.key === 'Escape') closeAdModal(); });
        </script>

        <div style="margin-bottom:30px;">
            <h1 style="margin:0 0 8px 0;">📺 投放素材库</h1>
            <div style="color:var(--dim);font-size:13px;">数据来源: AppGrowing / PiPiAds &nbsp;|&nbsp; 点击卡片预览素材</div>
        </div>
        <div style="display:flex;flex-direction:column;gap:12px;margin-bottom:30px;">${summaryData.map(d => `
        <div style="background:rgba(255,255,255,0.03);padding:14px 20px;border-radius:12px;border:1px solid rgba(255,255,255,0.05);display:flex;gap:20px;align-items:center;">
            <div style="font-size:20px;">🎯</div>
            <div>
                <div style="color:var(--primary);font-weight:bold;text-transform:uppercase;">${d.competitor || d.keyword}</div>
                <div style="font-size:12px;color:var(--dim);">平台: ${d.platform || 'AppGrowing'} &nbsp;|&nbsp; 总广告数: <span style="color:white;">${d.total_count || '?'}</span> &nbsp;|&nbsp; 已抓取: ${d.fetched_count || (d.data||[]).length} &nbsp;|&nbsp; 更新: ${d.fetchedAt || '-'}</div>
            </div>
        </div>`).join('')}</div>
        <div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:16px;">${cards}</div>

        <div style="display:flex;align-items:center;justify-content:center;gap:8px;margin:40px 0;flex-wrap:wrap;">
            <span style="font-size:12px;color:#555;margin-right:8px;">共 ${total} 条 · 第 ${page}/${totalPages} 页</span>
            ${page > 1 ? `<a href="/ads?comp=${activeComp}&page=1" class="page-btn">«</a>` : ''}
            ${page > 1 ? `<a href="/ads?comp=${activeComp}&page=${page-1}" class="page-btn">‹ 上一页</a>` : ''}
            ${Array.from({length: Math.min(totalPages, 9)}, (_, i) => {
                const mid = Math.min(Math.max(page, 5), totalPages - 4);
                const p = totalPages <= 9 ? i + 1 : i + mid - 4;
                if (p < 1 || p > totalPages) return '';
                return `<a href="/ads?comp=${activeComp}&page=${p}" class="page-btn${p === page ? ' active' : ''}">${p}</a>`;
            }).join('')}
            ${page < totalPages ? `<a href="/ads?comp=${activeComp}&page=${page+1}" class="page-btn">下一页 ›</a>` : ''}
            ${page < totalPages ? `<a href="/ads?comp=${activeComp}&page=${totalPages}" class="page-btn">»</a>` : ''}
        </div>
    `;

    res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
    res.end(getLayout(body, 'ads', allAds.length, progress, activeComp, comps, dbTotal));
}

function renderDashboardPage(res, bots, progress, activeComp, comps, dbTotal) {
    // 统计数据
    const compCount = {};
    const tagCount = {};
    bots.forEach(b => {
        const c = b.competitor || 'unknown';
        compCount[c] = (compCount[c] || 0) + 1;
        (b.tags || []).forEach(t => { tagCount[t] = (tagCount[t] || 0) + 1; });
    });
    const toInt = v => { try { return parseInt(v) || 0; } catch { return 0; } };
    const topBots = [...bots].sort((a,b) => toInt(b.chatCount) - toInt(a.chatCount)).slice(0, 8);
    const topTags = Object.entries(tagCount).sort((a,b) => b[1]-a[1]).slice(0, 10);
    const totalChats = bots.reduce((s,b) => s + toInt(b.chatCount), 0);

    // 按入库时间分组，生成最近入库时间轴（最新20条）
    const recentBots = [...bots]
        .filter(b => b.indexedAt)
        .sort((a,b) => b.indexedAt.localeCompare(a.indexedAt))
        .slice(0, 20);

    // 竞品分布数据（用于圆环图）
    const compEntries = Object.entries(compCount).sort((a,b) => b[1]-a[1]);
    const compColors = { polybuzz: '#7673ff', emochi: '#ff6b9d', joyland: '#00d4aa', talkie: '#ff9f43', privee: '#a29bfe', spicychat: '#fd79a8', crushon: '#e17055', rolechar: '#54a0ff', characterai: '#00cec9', seaart: '#ffeaa7', unknown: '#888' };
    const totalBotCount = bots.length;

    // B: 今日入库数量
    const todayStr = new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Shanghai' });
    const yesterdayStr = new Date(Date.now() - 86400000).toLocaleDateString('sv-SE', { timeZone: 'Asia/Shanghai' });
    const todayCount = bots.filter(b => (b.indexedAt || '').startsWith(todayStr)).length;
    const yesterdayCount = bots.filter(b => (b.indexedAt || '').startsWith(yesterdayStr)).length;
    const todayTrend = yesterdayCount > 0 ? Math.round((todayCount - yesterdayCount) / yesterdayCount * 100) : 0;

    // B: 流量涨幅 Top10
    let swRisingItems = [];
    try {
        const swData = JSON.parse(fs.readFileSync(SW_KEYWORD_PATH, 'utf-8'));
        let hiddenDomainsForDash = [];
        try { if (fs.existsSync(SW_HIDDEN_PATH)) hiddenDomainsForDash = JSON.parse(fs.readFileSync(SW_HIDDEN_PATH, 'utf-8')); } catch(e) {}
        const hiddenSetForDash = new Set(hiddenDomainsForDash);
        swRisingItems = (swData.data || [])
            .filter(x => x.clicks > 0 && x.change && parseFloat(x.change) > 0 && !hiddenSetForDash.has(x.domain))
            .sort((a, b) => parseFloat(b.change) - parseFloat(a.change))
            .slice(0, 10)
            .map(x => ({
                domain: x.domain,
                rank: x.rank,
                clicks: x.clicks,
                change: parseFloat(x.change) || 0,
                share: x.share,
                favicon: x.favicon || '',
            }));
    } catch(e) {}

    // E: 素材热度 Top10（appgrowing，非emochi，按曝光排序）
    let topMaterials = [];
    try {
        const matFiles = fs.readdirSync(AG_MATERIALS_DIR).filter(f => f.endsWith('_materials_all.json'));
        const toIntSafe = v => { try { return parseInt(String(v||'0').replace(/[^0-9]/g,'')) || 0; } catch { return 0; } };
        let allMats = [];
        matFiles.forEach(f => {
            try {
                const d = JSON.parse(fs.readFileSync(AG_MATERIALS_DIR + f, 'utf-8'));
                if (d.competitor === 'emochi') return;
                (d.data || []).forEach(m => allMats.push({
                    competitor: d.competitor,
                    cover: m.cover || '',
                    title: (m.slogan || '').slice(0, 50),
                    exposure: toIntSafe(m.exposure),
                    type: m.type === 202 ? 'video' : 'image',
                    media_url: m.media_url || '',
                }));
            } catch(e) {}
        });
        topMaterials = allMats.sort((a, b) => b.exposure - a.exposure).slice(0, 10);
    } catch(e) {}

    // 迷你折线图数据（模拟近7天，基于入库时间分布）
    const dayMap = {};
    bots.forEach(b => {
        const d = (b.indexedAt || '').slice(0, 10);
        if (d) dayMap[d] = (dayMap[d] || 0) + 1;
    });
    const sortedDays = Object.keys(dayMap).sort().slice(-7);
    const dayValues = sortedDays.map(d => dayMap[d]);
    const maxDayVal = Math.max(...dayValues, 1);

    // 折线图 SVG 路径生成（简易）
    const sparkW = 200, sparkH = 50;
    const sparkPoints = dayValues.map((v, i) => {
        const x = dayValues.length < 2 ? sparkW/2 : (i / (dayValues.length - 1)) * sparkW;
        const y = sparkH - (v / maxDayVal) * (sparkH - 6) - 3;
        return `${x},${y}`;
    }).join(' ');
    const sparkSvg = `<svg viewBox="0 0 ${sparkW} ${sparkH}" style="width:100%;height:50px;">
        <polyline points="${sparkPoints}" fill="none" stroke="#7673ff" stroke-width="2" stroke-linejoin="round"/>
        <polyline points="0,${sparkH} ${sparkPoints} ${sparkW},${sparkH}" fill="rgba(118,115,255,0.15)" stroke="none"/>
    </svg>`;

    // 横向条形图 rows
    const maxCompCount = compEntries.length > 0 ? compEntries[0][1] : 1;
    const barRows = compEntries.map(([comp, count]) => {
        const pct = Math.round((count / maxCompCount) * 100);
        const color = compColors[comp] || '#888';
        return `<div style="display:flex;align-items:center;gap:8px;margin-bottom:7px;">
            <div style="width:80px;text-align:right;font-size:12px;color:#ccc;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;" title="${comp}">${comp}</div>
            <div style="flex:1;background:#1e2235;border-radius:4px;height:14px;overflow:hidden;">
                <div id="bar-${comp}" style="width:${pct}%;height:100%;background:${color};border-radius:4px;transition:width 0.5s;"></div>
            </div>
            <div style="width:44px;font-size:12px;color:${color};font-weight:700;" id="comp-count-${comp}">${count}</div>
        </div>`;
    }).join('');

    // 消息推送流（最新入库动态）
    const feedItems = recentBots.map(b => {
        const compBadgeColor = compColors[b.competitor] || '#888';
        const chat = toInt(b.chatCount);
        const chatStr = chat > 0 ? (chat >= 1e6 ? `${(chat/1e6).toFixed(1)}M` : chat >= 1e3 ? `${(chat/1e3).toFixed(0)}K` : chat) : '';
        const tagsHtml = (b.tags||[]).slice(0,3).map(t =>
            `<span style="background:rgba(255,255,255,0.07);border-radius:4px;padding:1px 5px;font-size:9px;color:#8b8e9f;white-space:nowrap;">${t}</span>`
        ).join('');
        const mkSvgSSR = (c) => `<div class="feed-avatar-wrap" style="background:${c}15;"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg"><circle cx="12" cy="8" r="4" stroke="${c}" stroke-width="1.5" stroke-opacity="0.6"/><path d="M4 22c0-4.4 3.6-8 8-8s8 3.6 8 8" stroke="${c}" stroke-width="1.5" stroke-linecap="round" stroke-opacity="0.6"/></svg></div>`;
        const avatarHtml = b.avatar
            ? `<div style="width:32px;height:32px;flex-shrink:0;">
                <img class="feed-avatar" src="${b.avatar}" loading="lazy"
                     style="width:32px;height:32px;border-radius:6px;object-fit:cover;display:block;"
                     onerror="this.parentNode.innerHTML='${mkSvgSSR(compBadgeColor).replace(/'/g,'&#39;').replace(/"/g,'&quot;')}'">
               </div>`
            : mkSvgSSR(compBadgeColor);
        return `<div class="feed-item" data-key="${b.name}|${(b.indexedAt||'').slice(0,16)}">
            ${avatarHtml}
            <div class="feed-content" style="min-width:0;">
                <span class="feed-name">${b.name || '-'}</span>
                <div style="display:flex;align-items:center;gap:4px;flex-wrap:wrap;margin-top:2px;">
                    <span style="font-size:10px;color:${compBadgeColor};font-weight:600;">${b.competitor||''}</span>
                    ${chatStr ? `<span style="font-size:10px;color:#666;">💬 ${chatStr}</span>` : ''}
                    ${tagsHtml}
                </div>
            </div>
            <div class="feed-time">${(b.indexedAt||'').slice(11,16)}</div>
        </div>`;
    }).join('');

    // Top Bot 列表
    const topBotRows = topBots.map((b, i) => {
        const chat = toInt(b.chatCount);
        const chatLabel = chat >= 1e6 ? `${(chat/1e6).toFixed(1)}M` : chat >= 1e3 ? `${(chat/1e3).toFixed(0)}K` : chat;
        const barW = Math.round((chat / toInt(topBots[0].chatCount)) * 100);
        const col = compColors[b.competitor] || '#888';
        const avatarEl = b.avatar
            ? `<div style="width:28px;height:28px;flex-shrink:0;"><img src="${b.avatar}" loading="lazy" style="width:28px;height:28px;border-radius:6px;object-fit:cover;display:block;" onerror="this.parentNode.innerHTML='<svg width=\\'28\\' height=\\'28\\' viewBox=\\'0 0 24 24\\' style=\\'border-radius:6px;\\' xmlns=\\'http://www.w3.org/2000/svg\\'><rect width=\\'24\\' height=\\'24\\' rx=\\'6\\' fill=\\'${col}18\\'/><circle cx=\\'12\\' cy=\\'8\\' r=\\'4\\' stroke=\\'${col}\\' stroke-width=\\'1.5\\' stroke-opacity=\\'.6\\' fill=\\'none\\'/><path d=\\'M4 22c0-4.4 3.6-8 8-8s8 3.6 8 8\\' stroke=\\'${col}\\' stroke-width=\\'1.5\\' stroke-linecap=\\'round\\' stroke-opacity=\\'.6\\' fill=\\'none\\'/></svg>'"></div>`
            : `<svg width="28" height="28" viewBox="0 0 24 24" style="border-radius:6px;flex-shrink:0;" xmlns="http://www.w3.org/2000/svg"><rect width="24" height="24" rx="6" fill="${col}18"/><circle cx="12" cy="8" r="4" stroke="${col}" stroke-width="1.5" stroke-opacity=".6" fill="none"/><path d="M4 22c0-4.4 3.6-8 8-8s8 3.6 8 8" stroke="${col}" stroke-width="1.5" stroke-linecap="round" stroke-opacity=".6" fill="none"/></svg>`;
        return `<div class="top-bot-row">
            <span class="rank">${i+1}</span>
            ${avatarEl}
            <div style="flex:1;min-width:0;">
                <div style="font-size:12px;color:#e0e0e0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${b.name||'-'}</div>
                <div style="height:3px;background:rgba(255,255,255,0.06);border-radius:2px;margin-top:4px;">
                    <div style="width:${barW}%;height:100%;background:${col};border-radius:2px;"></div>
                </div>
            </div>
            <span id="topbot-chat-${i}" style="font-size:11px;color:${col};font-weight:700;flex-shrink:0;">${chatLabel}</span>
        </div>`;
    }).join('');

    // Top Tag 列表
    const maxTagVal = topTags[0]?.[1] || 1;
    const topTagRows = topTags.map(([tag, count], i) => {
        const barW = Math.round((count / maxTagVal) * 100);
        return `<div style="margin-bottom:8px;">
            <div style="display:flex;justify-content:space-between;font-size:11px;margin-bottom:3px;">
                <span style="color:#e0e0e0;">${tag}</span><span id="tag-count-${i}" style="color:#7673ff;">${count}</span>
            </div>
            <div style="height:4px;background:rgba(255,255,255,0.06);border-radius:2px;">
                <div id="tag-bar-${i}" style="width:${barW}%;height:100%;background:linear-gradient(90deg,#7673ff,#ff6b9d);border-radius:2px;transition:width 0.4s;"></div>
            </div>
        </div>`;
    }).join('');

    const compColorsJson = JSON.stringify(compColors);

    const body = `
    <style>
        .db-grid { display:grid; grid-template-columns:repeat(4,1fr); gap:16px; padding:24px; }
        .db-card { background:#1a1d2e; border:1px solid rgba(255,255,255,0.06); border-radius:16px; padding:20px; }
        .db-card.span2 { grid-column:span 2; }
        .db-card.span3 { grid-column:span 3; }
        .stat-value { font-size:28px; font-weight:800; color:#fff; margin:6px 0 2px; }
        /* 数字滚轮 */
        .nw { display:inline-flex; align-items:center; height:34px; overflow:hidden; }
        .nw-digit { width:18px; height:34px; overflow:hidden; position:relative; }
        .nw-track { position:absolute; top:0; left:0; width:100%; transition:top 0.65s cubic-bezier(0.22,1,0.36,1); }
        .nw-track div { height:34px; line-height:34px; text-align:center; font-size:28px; font-weight:800; color:#fff; }
        .nw-sep { font-size:28px; font-weight:800; color:#fff; line-height:34px; }
        .stat-label { font-size:11px; color:#8b8e9f; text-transform:uppercase; letter-spacing:0.5px; }
        .stat-sub { font-size:11px; color:#8b8e9f; }
        .section-title { font-size:12px; color:#8b8e9f; text-transform:uppercase; letter-spacing:1px; margin-bottom:16px; font-weight:600; }
        .feed-list { display:flex; flex-direction:column; gap:10px; max-height:300px; overflow-y:auto; }
        @keyframes feedSlideIn { from { opacity:0; transform:translateY(-18px); } to { opacity:1; transform:translateY(0); } }
        .feed-avatar { width:32px;height:32px;border-radius:6px;object-fit:cover;flex-shrink:0;display:block;background:rgba(255,255,255,0.06); }
        .feed-avatar-wrap { width:32px;height:32px;border-radius:6px;flex-shrink:0;background:rgba(255,255,255,0.05);display:flex;align-items:center;justify-content:center; }
        .feed-avatar-wrap svg { display:block; }
        .feed-item { display:flex; align-items:center; gap:10px; padding:6px 0; border-bottom:1px solid rgba(255,255,255,0.04); }
        .feed-item-new { animation:feedSlideIn 0.35s cubic-bezier(0.22,1,0.36,1) both; }
        .feed-dot { width:8px; height:8px; border-radius:50%; flex-shrink:0; }
        .feed-content { flex:1; min-width:0; }
        .feed-name { display:block; font-size:12px; color:#e0e0e0; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
        .feed-meta { font-size:10px; color:#8b8e9f; }
        .feed-time { font-size:10px; color:#555; flex-shrink:0; }
        .top-bot-row { display:flex; align-items:center; gap:10px; }
        .rank { font-size:11px; color:#555; width:16px; flex-shrink:0; }
        .comp-legend { display:flex; flex-wrap:wrap; gap:10px; margin-top:12px; }
        .comp-pill { display:flex; align-items:center; gap:6px; font-size:11px; color:#e0e0e0; }
        .comp-dot { width:8px; height:8px; border-radius:50%; }
        .blink { animation: blink 2s infinite; }
        @keyframes blink { 0%,100%{opacity:1} 50%{opacity:0.3} }
        @keyframes spin { from{transform:rotate(0deg)} to{transform:rotate(360deg)} }

        /* 入库进度条幅 */
        #ingest-bar { display:none; padding:0 24px 0; }
        .ingest-wrap { background:#0e1420; border:1px solid rgba(118,115,255,0.25); border-radius:14px; padding:14px 20px; display:flex; flex-direction:column; gap:10px; }
        .ingest-header { display:flex; align-items:center; justify-content:space-between; }
        .ingest-title { font-size:12px; font-weight:700; color:#fff; display:flex; align-items:center; gap:8px; }
        .ingest-jobs { display:flex; flex-wrap:wrap; gap:10px; }
        .ingest-job { flex:1; min-width:200px; background:rgba(255,255,255,0.03); border-radius:10px; padding:10px 14px; border:1px solid rgba(255,255,255,0.05); }
        .ingest-job-header { display:flex; justify-content:space-between; align-items:center; margin-bottom:8px; }
        .ingest-comp { font-size:11px; font-weight:700; }
        .ingest-phase { font-size:10px; color:#8b8e9f; max-width:140px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
        .ingest-prog-bar { height:4px; background:rgba(255,255,255,0.07); border-radius:2px; overflow:hidden; }
        .ingest-prog-fill { height:100%; border-radius:2px; transition:width 0.4s; }
        .ingest-stats { display:flex; gap:12px; margin-top:6px; font-size:10px; color:#8b8e9f; }
        .ingest-stat-val { color:#e0e0e0; font-weight:600; }
        .pulse { animation:pulse 1.5s infinite; }
        @keyframes pulse { 0%,100%{box-shadow:0 0 0 0 rgba(118,115,255,0.4)} 50%{box-shadow:0 0 0 6px rgba(118,115,255,0)} }
    </style>

    <!-- 入库进度条幅（前端轮询，有任务才显示） -->
    <div id="ingest-bar">
        <div class="ingest-wrap">
            <div class="ingest-header">
                <div class="ingest-title">
                    <span class="pulse" style="width:8px;height:8px;border-radius:50%;background:#7673ff;display:inline-block;"></span>
                    正在入库
                </div>
                <span id="ingest-updated" style="font-size:10px;color:#555;"></span>
            </div>
            <div class="ingest-jobs" id="ingest-jobs"></div>
        </div>
    </div>

    <script>
    const COMP_COLORS = ${compColorsJson};
    function formatNum(n) { return n >= 1e6 ? (n/1e6).toFixed(1)+'M' : n >= 1e3 ? (n/1e3).toFixed(0)+'K' : n; }

    async function pollJobs() {
        try {
            const r = await fetch('/api/jobs-proxy');
            const jobs = await r.json();
            const running = jobs.filter(j => j.status === 'running' && j.scraper !== 'reddit');
            const bar = document.getElementById('ingest-bar');
            const container = document.getElementById('ingest-jobs');
            const updatedEl = document.getElementById('ingest-updated');

            if (running.length === 0) {
                bar.style.display = 'none';
                return;
            }

            bar.style.display = 'block';
            updatedEl.textContent = '更新于 ' + new Date().toLocaleTimeString('zh-CN', {hour:'2-digit',minute:'2-digit',second:'2-digit'});

            container.innerHTML = running.map(job => {
                const p = job.progress || {};
                const scraper = job.scraper || 'polybuzz';
                const color = COMP_COLORS[scraper] || '#7673ff';
                const total = p.tags_total || p.phases_total || 1;
                const done = p.tags_done || p.phases_done || 0;
                const pct = total > 0 ? Math.round((done / total) * 100) : 0;
                const currentLabel = p.current_tag || p.current_phase || '—';
                const added = p.push_added || 0;
                const updated = p.push_updated || 0;
                const scraped = p.bots_scraped || 0;
                const errors = (p.errors || []).length;

                return \`<div class="ingest-job">
                    <div class="ingest-job-header">
                        <span class="ingest-comp" style="color:\${color}">\${scraper.toUpperCase()}</span>
                        <span class="ingest-phase">📍 \${currentLabel}</span>
                    </div>
                    <div class="ingest-prog-bar">
                        <div class="ingest-prog-fill" style="width:\${pct}%;background:\${color};"></div>
                    </div>
                    <div style="display:flex;justify-content:space-between;margin-top:4px;">
                        <span style="font-size:10px;color:#8b8e9f;">\${done}/\${total} \${scraper==='talkie'?'tab':'tag'}s</span>
                        <span style="font-size:10px;color:\${color};font-weight:700;">\${pct}%</span>
                    </div>
                    <div class="ingest-stats">
                        <span>抓取 <span class="ingest-stat-val">\${scraped}</span></span>
                        <span>新增 <span class="ingest-stat-val" style="color:#00d4aa;">\${added}</span></span>
                        <span>更新 <span class="ingest-stat-val" style="color:#7673ff;">\${updated}</span></span>
                        \${errors > 0 ? '<span>错误 <span class="ingest-stat-val" style="color:#ff6b6b;">' + errors + '</span></span>' : ''}
                    </div>
                </div>\`;
            }).join('');
        } catch(e) {}
    }

    pollJobs();
    setInterval(pollJobs, 3000);
    </script>
    <div class="db-grid">

        <!-- 统计卡片行 -->
        <div class="db-card">
            <div class="stat-label">Bot 总量</div>
            <div class="stat-value" id="stat-total"><span class="nw" data-val="${totalBotCount.toLocaleString()}"></span></div>
            <div class="stat-sub">全平台去重</div>
        </div>
        <div class="db-card">
            <div class="stat-label">总对话量</div>
            <div class="stat-value" id="stat-chats"><span class="nw" data-val="${(totalChats/1e6).toFixed(0)}M"></span></div>
            <div class="stat-sub">累计 Chat Count</div>
        </div>
        <div class="db-card">
            <div class="stat-label">覆盖 Tag</div>
            <div class="stat-value" id="stat-tags"><span class="nw" data-val="${Object.keys(tagCount).length}"></span></div>
            <div class="stat-sub">内容垂类</div>
        </div>
        <div class="db-card">
            <div class="stat-label">竞品数量</div>
            <div class="stat-value" id="stat-comps"><span class="nw" data-val="${compEntries.length}"></span></div>
            <div class="stat-sub" id="stat-comps-sub">${compEntries.map(([c])=>c).join(' / ')}</div>
        </div>

        <!-- 角色宇宙 3D 预览 -->
        <div class="db-card span2" style="padding:0;overflow:hidden;position:relative;grid-row:span 2;min-height:400px;">
            <!-- 顶部 overlay 栏 -->
            <div style="position:absolute;top:0;left:0;right:0;z-index:2;display:flex;align-items:center;gap:8px;padding:10px 14px;background:linear-gradient(to bottom,rgba(13,17,27,0.88) 0%,transparent 100%);">
                <span style="font-size:12px;color:#8b8e9f;text-transform:uppercase;letter-spacing:1px;font-weight:600;white-space:nowrap;">🌌 向量图</span>
                <a href="/universe" style="font-size:11px;color:#7673ff;text-decoration:none;white-space:nowrap;">全屏 →</a>
                <div style="flex:1;"></div>
                <!-- 已向量化数量 -->
                <span id="vec-count-badge" style="font-size:11px;color:#555;white-space:nowrap;"></span>
                <!-- 向量化进行中呼吸灯 -->
                <span id="vec-running-badge" style="display:none;align-items:center;gap:5px;background:rgba(0,212,170,0.12);border:1px solid rgba(0,212,170,0.3);border-radius:20px;padding:2px 8px;">
                    <span style="width:6px;height:6px;border-radius:50%;background:#00d4aa;animation:pulse 1.5s infinite;display:inline-block;"></span>
                    <span style="font-size:10px;color:#00d4aa;font-weight:600;">向量化中</span>
                </span>
            </div>
            <iframe src="/viz/3d_map.html" style="width:100%;height:100%;border:none;display:block;position:absolute;inset:0;"
                    loading="lazy" title="角色宇宙 3D"></iframe>
        </div>

        <!-- 竞品分布条形图 -->
        <div class="db-card span2">
            <div class="section-title">🥊 竞品分布 <span style="font-size:11px;color:#666;font-weight:400;margin-left:6px;">共 ${totalBotCount.toLocaleString()} 条</span></div>
            <div id="comp-bar-chart" style="padding:4px 0;">
                ${barRows}
            </div>
        </div>

        <!-- 实时入库动态（span2，更宽） -->
        <div class="db-card span2">
            <div class="section-title">
                <span class="blink" style="color:#00d4aa;">●</span> 最新入库动态
            </div>
            <div class="feed-list" id="feed-list">${feedItems}</div>
        </div>

        <!-- Top Tag -->
        <div class="db-card" style="display:flex;flex-direction:column;">
            <div class="section-title">🏷️ 热门 Tag</div>
            <div style="flex:1;display:flex;flex-direction:column;justify-content:space-between;">
                ${topTagRows}
            </div>
        </div>

        <!-- Top Bot（缩成1格） -->
        <div class="db-card" style="display:flex;flex-direction:column;">
            <div class="section-title">🏆 热度 Top Bot</div>
            <div style="flex:1;display:flex;flex-direction:column;justify-content:space-between;">
                ${topBotRows}
            </div>
        </div>

        <!-- B: 竞品流量涨幅 Top10 -->
        <div class="db-card" style="display:flex;flex-direction:column;">
            <div class="section-title">📈 竞品流量涨幅 Top10</div>
            <div style="flex:1;display:flex;flex-direction:column;justify-content:space-between;">
                ${swRisingItems.map((it, i) => {
                    const maxChg = swRisingItems[0] ? swRisingItems[0].change : 1;
                    const pct = Math.min(Math.round(it.change / maxChg * 100), 100);
                    const chgStr = it.change >= 1000 ? `${(it.change/1000).toFixed(1)}K%` : `${it.change.toFixed(1)}%`;
                    return `<div style="display:flex;align-items:center;gap:6px;">
                        <div style="width:14px;font-size:10px;color:#555;text-align:right;">${i+1}</div>
                        ${it.favicon ? `<img src="${it.favicon}" style="width:14px;height:14px;border-radius:2px;flex-shrink:0;" onerror="this.style.display='none'">` : '<div style="width:14px;"></div>'}
                        <div style="flex:1;min-width:0;font-size:11px;color:#ccc;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;" title="${it.domain}">${it.domain}</div>
                        <div style="width:36px;font-size:10px;color:#8b8e9f;text-align:right;">${it.clicks.toLocaleString()}</div>
                        <div style="width:46px;font-size:10px;color:#00d4aa;font-weight:700;text-align:right;">+${chgStr}</div>
                    </div>`;
                }).join('')}
            </div>
        </div>

        <!-- E: 竞品素材热度 Top10 -->
        <div class="db-card" style="display:flex;flex-direction:column;">
            <div class="section-title">🎬 竞品素材热度 Top10</div>
            <div style="flex:1;display:flex;flex-direction:column;justify-content:space-between;">
                ${topMaterials.map((m, i) => {
                    const compColor = {'polybuzz':'#7673ff','emochi':'#ff6b9d','joyland':'#00d4aa','talkie':'#ff9f43','privee':'#a29bfe','spicychat':'#fd79a8','crushon':'#e17055','rolechar':'#54a0ff','characterai':'#00cec9','seaart':'#ffeaa7'}[m.competitor] || '#888';
                    return `<div style="display:flex;align-items:center;gap:8px;">
                        <div style="width:14px;font-size:10px;color:#555;text-align:right;flex-shrink:0;">${i+1}</div>
                        ${m.cover ? `<img src="${m.cover}" style="width:32px;height:32px;border-radius:4px;object-fit:cover;flex-shrink:0;" onerror="this.style.display='none'">` : `<div style="width:32px;height:32px;border-radius:4px;background:${compColor}22;flex-shrink:0;display:flex;align-items:center;justify-content:center;font-size:10px;">${m.type==='video'?'▶':'🖼'}</div>`}
                        <div style="flex:1;min-width:0;">
                            <div style="font-size:11px;color:#ccc;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${m.title || '—'}</div>
                            <div style="font-size:10px;color:${compColor};">${m.competitor}</div>
                        </div>
                        <div style="font-size:10px;color:#8b8e9f;white-space:nowrap;">${m.exposure.toLocaleString()}</div>
                    </div>`;
                }).join('')}
            </div>
        </div>

        <!-- ══ 向量库模块分割线 ══ -->
        <div style="grid-column:1/-1;margin:8px 0 4px;display:flex;align-items:center;gap:12px;">
            <span style="font-size:11px;color:#555;text-transform:uppercase;letter-spacing:1.5px;font-weight:600;">🧠 向量库洞察</span>
            <div style="flex:1;height:1px;background:rgba(255,255,255,0.06);"></div>
        </div>

        <!-- A: 收录率 -->
        <div class="db-card">
            <div class="section-title">📦 向量库收录率</div>
            <div style="display:flex;align-items:flex-end;gap:6px;margin-bottom:12px;">
                <span style="font-size:36px;font-weight:800;color:#7673ff;line-height:1;" id="vec-coverage">—</span>
                <span style="font-size:14px;color:#8b8e9f;margin-bottom:6px;">%</span>
            </div>
            <div style="font-size:12px;color:#8b8e9f;margin-bottom:10px;">
                已向量化 <span id="vec-total" style="color:#e0e0e0;font-weight:600;">—</span> / 数据库 <span id="vec-db-total" style="color:#e0e0e0;font-weight:600;">—</span> 条
            </div>
            <div style="background:#1e2235;border-radius:6px;height:8px;overflow:hidden;">
                <div id="vec-coverage-bar" style="height:100%;background:linear-gradient(90deg,#7673ff,#00d4aa);border-radius:6px;width:0%;transition:width 0.8s ease;"></div>
            </div>
            <div style="margin-top:10px;font-size:11px;color:#555;">最后更新: <span id="vec-last-update">—</span></div>
        </div>

        <!-- B: 垂类分布 Top 10 -->
        <div class="db-card">
            <div class="section-title">🗂️ 垂类分布 Top 10</div>
            <div id="vec-tag-bars" style="display:flex;flex-direction:column;gap:6px;"></div>
        </div>

        <!-- C: 健康状态 -->
        <div class="db-card">
            <div class="section-title">🩺 向量库健康</div>
            <div style="display:grid;grid-template-columns:1fr 1fr;gap:12px;">
                <div style="background:#1e2235;border-radius:12px;padding:12px;text-align:center;">
                    <div style="font-size:22px;font-weight:800;color:#00d4aa;" id="vec-health-vec">—</div>
                    <div style="font-size:10px;color:#8b8e9f;margin-top:3px;">已向量化</div>
                </div>
                <div style="background:#1e2235;border-radius:12px;padding:12px;text-align:center;">
                    <div style="font-size:22px;font-weight:800;color:#ff9f43;" id="vec-health-pending">—</div>
                    <div style="font-size:10px;color:#8b8e9f;margin-top:3px;">待同步</div>
                </div>
                <div style="background:#1e2235;border-radius:12px;padding:12px;text-align:center;">
                    <div style="font-size:22px;font-weight:800;color:#7673ff;" id="vec-health-tags">—</div>
                    <div style="font-size:10px;color:#8b8e9f;margin-top:3px;">唯一 Tag 数</div>
                </div>
                <div style="background:#1e2235;border-radius:12px;padding:12px;text-align:center;">
                    <div style="font-size:22px;font-weight:800;color:#ff6b9d;" id="vec-health-today">—</div>
                    <div style="font-size:10px;color:#8b8e9f;margin-top:3px;">今日新增</div>
                </div>
            </div>
        </div>

        <!-- D: 竞品向量分布气泡 -->
        <div class="db-card">
            <div class="section-title">🫧 竞品向量分布</div>
            <div id="vec-bubbles" style="display:flex;flex-wrap:wrap;gap:8px;align-items:flex-end;padding:4px 0;"></div>
        </div>

        <!-- E: 今日新垂类 -->
        <div class="db-card">
            <div class="section-title">✨ 今日新垂类</div>
            <div id="vec-new-tags" style="display:flex;flex-wrap:wrap;gap:8px;padding:4px 0;">
                <span style="font-size:12px;color:#555;">加载中...</span>
            </div>
            <div style="margin-top:10px;font-size:11px;color:#555;">今日新出现（昨日未见过）的 tag</div>
        </div>

    </div>
    <script>
    (function() {
        const COMP_COLORS = ${compColorsJson};
        function fmtNum(n) { return n >= 1e6 ? (n/1e6).toFixed(1)+'M' : n >= 1e3 ? (n/1e3).toFixed(0)+'K' : String(n); }
        // ── 数字滚轮核心 ──────────────────────────────────────────────
        function nwRender(el, val) {
            const H = 34;
            el.innerHTML = '';
            el.dataset.val = String(val);
            String(val).split('').forEach(ch => {
                if (!/\d/.test(ch)) {
                    const s = document.createElement('span');
                    s.className = 'nw-sep'; s.textContent = ch;
                    el.appendChild(s);
                } else {
                    const digit = document.createElement('div');
                    digit.className = 'nw-digit';
                    const track = document.createElement('div');
                    track.className = 'nw-track';
                    track.style.transition = 'none';
                    track.style.top = '0px'; // 从顶部开始
                    for (let i = 0; i <= 9; i++) {
                        const d = document.createElement('div');
                        d.textContent = i; track.appendChild(d);
                    }
                    digit.appendChild(track);
                    el.appendChild(digit);
                    const n = parseInt(ch);
                    // 先渲染到 DOM，再触发动画滚到目标
                    requestAnimationFrame(() => requestAnimationFrame(() => {
                        track.style.transition = 'top 0.8s cubic-bezier(0.22,1,0.36,1)';
                        track.style.top = (-n * H) + 'px';
                    }));
                }
            });
        }

        function nwUpdate(el, newVal) {
            if (el.dataset.val === String(newVal)) return;
            const oldVal = el.dataset.val || '';
            const sameStruct = [...String(newVal)].map(c => /\d/.test(c) ? 'd' : c).join('') ===
                               [...String(oldVal)].map(c => /\d/.test(c) ? 'd' : c).join('');
            if (!sameStruct) {
                nwRender(el, newVal);
                return;
            }
            el.dataset.val = String(newVal);
            const H = 34;
            const tracks = el.querySelectorAll('.nw-track');
            const oldDigits = [...String(oldVal)].filter(c => /\d/.test(c));
            const newDigits = [...String(newVal)].filter(c => /\d/.test(c));
            tracks.forEach((track, i) => {
                const oldN = parseInt(oldDigits[i] || '0');
                const newN = parseInt(newDigits[i] || '0');
                if (oldN === newN) return; // 这一位没变，跳过
                // 先无动画回到旧位置（确保起点正确），再滚到新位置
                track.style.transition = 'none';
                track.style.top = (-oldN * H) + 'px';
                requestAnimationFrame(() => requestAnimationFrame(() => {
                    track.style.transition = 'top 0.8s cubic-bezier(0.22,1,0.36,1)';
                    track.style.top = (-newN * H) + 'px';
                }));
            });
        }

        function animateVal(el, newText) {
            if (!el) return;
            // 找 .nw 子元素（stat 卡片）
            const nw = el.classList && el.classList.contains('nw') ? el
                     : (el.querySelector ? el.querySelector('.nw') : null);
            if (nw) {
                if (!nw.dataset.val) nwRender(nw, newText);
                else nwUpdate(nw, newText);
                return;
            }
            if (el.textContent === newText) return;
            el.style.transition = 'opacity 0.2s';
            el.style.opacity = '0.3';
            setTimeout(() => { el.textContent = newText; el.style.opacity = '1'; }, 200);
        }

        // 初始化所有 .nw
        document.querySelectorAll('.nw[data-val]').forEach(w => nwRender(w, w.dataset.val));
        async function refreshStats() {
            try {
                const r = await fetch('/api/dashboard-stats');
                const d = await r.json();
                if (!d.total) return;

                animateVal(document.getElementById('stat-total'), d.total.toLocaleString());
                animateVal(document.getElementById('stat-chats'), (d.totalChats/1e6).toFixed(0)+'M');
                animateVal(document.getElementById('stat-tags'), String(d.tagCount));
                const compEntries = Object.entries(d.compCount).sort((a,b)=>b[1]-a[1]);
                animateVal(document.getElementById('stat-comps'), String(compEntries.length));
                if (d.todayCount !== undefined) {
                    const el = document.getElementById('today-count');
                    if (el) animateVal(el, d.todayCount.toLocaleString());
                }
                const subEl = document.getElementById('stat-comps-sub');
                if (subEl) subEl.textContent = compEntries.map(([c])=>c).join(' / ');

                // 更新条形图
                const maxCount = compEntries.length > 0 ? compEntries[0][1] : 1;
                compEntries.forEach(([comp, count]) => {
                    const el = document.getElementById('comp-count-' + comp);
                    if (el) animateVal(el, String(count));
                    const bar = document.getElementById('bar-' + comp);
                    if (bar) bar.style.width = Math.round((count / maxCount) * 100) + '%';
                });

                // 更新最新入库动态 — 只插入新条目，滑入动画
                const feed = document.getElementById('feed-list');
                if (feed && d.recentBots && d.recentBots.length) {
                    // 获取当前已渲染的 bot 名称集合（用 data-key 标记）
                    const existingKeys = new Set(
                        Array.from(feed.querySelectorAll('[data-key]')).map(el => el.dataset.key)
                    );
                    const newItems = d.recentBots.filter(b => !existingKeys.has(b.name + '|' + (b.indexedAt||'').slice(0,16)));
                    if (newItems.length > 0) {
                        // 将新条目插到顶部，带滑入动画
                        newItems.reverse().forEach(b => {
                            const col = COMP_COLORS[b.competitor] || '#888';
                            const chat = b.chatCount > 0 ? fmtNum(b.chatCount) : '';
                            const key = b.name + '|' + (b.indexedAt||'').slice(0,16);
                            const tags = (b.tags||[]).slice(0,3).map(t =>
                                \`<span style="background:rgba(255,255,255,0.07);border-radius:4px;padding:1px 5px;font-size:9px;color:#8b8e9f;white-space:nowrap;">\${t}</span>\`
                            ).join('');
                            const mkSvgJs = (c) => \`<div class="feed-avatar-wrap" style="background:\${c}15;"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg"><circle cx="12" cy="8" r="4" stroke="\${c}" stroke-width="1.5" stroke-opacity="0.6"/><path d="M4 22c0-4.4 3.6-8 8-8s8 3.6 8 8" stroke="\${c}" stroke-width="1.5" stroke-linecap="round" stroke-opacity="0.6"/></svg></div>\`;
                            const svgHtml = mkSvgJs(col).replace(/'/g,"&#39;").replace(/"/g,'&quot;');
                            const avatar = b.avatar
                                ? \`<div style="width:32px;height:32px;flex-shrink:0;"><img class="feed-avatar" src="\${b.avatar}" loading="lazy" style="width:32px;height:32px;border-radius:6px;object-fit:cover;display:block;" onerror="this.parentNode.innerHTML='\${svgHtml}'"></div>\`
                                : mkSvgJs(col);
                            const div = document.createElement('div');
                            div.className = 'feed-item feed-item-new';
                            div.dataset.key = key;
                            div.innerHTML =
                                avatar +
                                '<div class="feed-content" style="min-width:0;">' +
                                    '<span class="feed-name">'+(b.name||'-')+'</span>' +
                                    '<div style="display:flex;align-items:center;gap:4px;flex-wrap:wrap;margin-top:2px;">' +
                                        '<span style="font-size:10px;color:'+col+';font-weight:600;">'+(b.competitor||'')+'</span>' +
                                        (chat ? '<span style="font-size:10px;color:#666;">💬 '+chat+'</span>' : '') +
                                        tags +
                                    '</div>' +
                                '</div>' +
                                '<div class="feed-time">'+((b.indexedAt||'').slice(11,16))+'</div>';
                            feed.insertBefore(div, feed.firstChild);
                        });
                        // 超出 20 条时截断尾部
                        while (feed.children.length > 20) feed.removeChild(feed.lastChild);
                    }
                }

                // 更新 Top Bot 数字（仅更新 chat 数值，不重绘整行）
                if (d.topBots) {
                    d.topBots.forEach((b, i) => {
                        const el = document.getElementById('topbot-chat-' + i);
                        if (el) animateVal(el, fmtNum(b.chatCount));
                    });
                }

                // 更新 Top Tag
                if (d.topTags) {
                    const maxVal = d.topTags[0]?.[1] || 1;
                    d.topTags.forEach(([tag, count], i) => {
                        const countEl = document.getElementById('tag-count-' + i);
                        const barEl = document.getElementById('tag-bar-' + i);
                        if (countEl) animateVal(countEl, String(count));
                        if (barEl) barEl.style.width = Math.round((count/maxVal)*100) + '%';
                    });
                }
            } catch(e) {}
        }
        setInterval(refreshStats, 8000);

        // ── 向量库统计刷新 ──────────────────────────────────────────
        const BUBBLE_COLORS = { polybuzz:'#7673ff', emochi:'#ff6b9d', joyland:'#00d4aa', talkie:'#ff9f43',
            privee:'#a29bfe', spicychat:'#fd79a8', crushon:'#e17055', rolechar:'#54a0ff',
            characterai:'#00cec9', seaart:'#ffeaa7' };

        async function refreshVecStats() {
            try {
                const r = await fetch('/api/vec-stats');
                const d = await r.json();
                if (d.error) return;

                // A: 收录率
                animateVal(document.getElementById('vec-coverage'), String(d.coverage));
                animateVal(document.getElementById('vec-total'), (d.vec_total||0).toLocaleString());
                // 更新角色宇宙卡片的 bot 数量
                const vcb = document.getElementById('vec-count-badge');
                if (vcb) vcb.textContent = (d.vec_total||0).toLocaleString() + ' bots';
                animateVal(document.getElementById('vec-db-total'), (d.db_total||0).toLocaleString());
                const bar = document.getElementById('vec-coverage-bar');
                if (bar) bar.style.width = Math.min(d.coverage, 100) + '%';
                const lu = document.getElementById('vec-last-update');
                if (lu && d.last_update) lu.textContent = d.last_update.slice(0,16);

                // B: 垂类分布条形图
                const tagBars = document.getElementById('vec-tag-bars');
                if (tagBars && d.top_tags && d.top_tags.length) {
                    const maxVal = d.top_tags[0][1] || 1;
                    tagBars.innerHTML = d.top_tags.map(([tag, cnt]) => {
                        const pct = Math.round((cnt / maxVal) * 100);
                        return \`<div style="display:flex;align-items:center;gap:8px;">
                            <div style="width:72px;text-align:right;font-size:11px;color:#ccc;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;" title="\${tag}">\${tag}</div>
                            <div style="flex:1;background:#1e2235;border-radius:3px;height:10px;overflow:hidden;">
                                <div style="width:\${pct}%;height:100%;background:linear-gradient(90deg,#7673ff,#ff6b9d);border-radius:3px;transition:width 0.6s;"></div>
                            </div>
                            <div style="width:36px;font-size:11px;color:#8b8e9f;">\${cnt}</div>
                        </div>\`;
                    }).join('');
                }

                // C: 健康状态
                animateVal(document.getElementById('vec-health-vec'), (d.vec_total||0).toLocaleString());
                animateVal(document.getElementById('vec-health-pending'), Math.max(0, (d.db_total||0)-(d.vec_total||0)).toLocaleString());
                animateVal(document.getElementById('vec-health-tags'), (d.unique_tags||0).toLocaleString());
                animateVal(document.getElementById('vec-health-today'), (d.today_count||0).toLocaleString());

                // D: 气泡图
                const bubbles = document.getElementById('vec-bubbles');
                if (bubbles && d.comp_dist) {
                    const entries = Object.entries(d.comp_dist).sort((a,b)=>b[1]-a[1]);
                    const maxBubble = entries[0]?.[1] || 1;
                    bubbles.innerHTML = entries.map(([comp, cnt]) => {
                        const size = Math.round(28 + (cnt / maxBubble) * 52);
                        const col = BUBBLE_COLORS[comp] || '#888';
                        return \`<div title="\${comp}: \${cnt}" style="display:flex;flex-direction:column;align-items:center;gap:4px;cursor:default;">
                            <div style="width:\${size}px;height:\${size}px;border-radius:50%;background:\${col}22;border:2px solid \${col};display:flex;align-items:center;justify-content:center;transition:all 0.5s;">
                                <span style="font-size:\${Math.max(8, Math.round(size*0.25))}px;color:\${col};font-weight:700;">\${cnt>=1000?(cnt/1000).toFixed(1)+'k':cnt}</span>
                            </div>
                            <span style="font-size:9px;color:#8b8e9f;max-width:\${size+8}px;text-align:center;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">\${comp}</span>
                        </div>\`;
                    }).join('');
                }

                // E: 今日新垂类
                const newTagsEl = document.getElementById('vec-new-tags');
                if (newTagsEl) {
                    if (d.new_tags && d.new_tags.length) {
                        newTagsEl.innerHTML = d.new_tags.map(([tag, cnt]) =>
                            \`<span style="background:rgba(118,115,255,0.15);border:1px solid rgba(118,115,255,0.3);border-radius:20px;padding:4px 10px;font-size:12px;color:#a0a0ff;cursor:default;" title="\${cnt} bots">\${tag} <strong style="color:#7673ff;">\${cnt}</strong></span>\`
                        ).join('');
                    } else {
                        newTagsEl.innerHTML = '<span style="font-size:12px;color:#555;">今日暂无新垂类</span>';
                    }
                }
            } catch(e) { /* silent */ }
        }

        refreshVecStats();
        setInterval(refreshVecStats, 30000); // 向量库 30 秒刷一次

        // 呼吸灯：检测向量化进程是否在运行
        const vecBadge = document.getElementById('vec-running-badge');
        let _vecWasRunning = false;
        async function checkVecRunning() {
            try {
                const r = await fetch('/api/vec-running');
                const d = await r.json();
                if (vecBadge) vecBadge.style.display = d.running ? 'flex' : 'none';
                // 刚跑完 → 刷新向量库统计
                if (_vecWasRunning && !d.running) refreshVecStats();
                _vecWasRunning = d.running;
            } catch(e) {}
        }
        checkVecRunning();
        setInterval(checkVecRunning, 5000); // 每 5 秒检查一次

        // SSE：push 入库时立刻刷新，无需等待轮询
        (function connectSSE() {
            const es = new EventSource('/api/events');
            es.addEventListener('stats-updated', () => refreshStats());
            es.onerror = () => { es.close(); setTimeout(connectSSE, 3000); };
        })();
    })();
    </script>`;

    res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
    res.end(getLayout(body, 'dashboard', bots.length, progress, activeComp, comps, dbTotal));
}

function renderAdBoardPage(res, allAdsData, agData, activeComp, comps, dbTotal, progress) {
    const COMP_COLORS = { polybuzz:'#7673ff', emochi:'#ff6b9d', joyland:'#00d4aa', talkie:'#ff9f43', privee:'#a29bfe', spicychat:'#fd79a8', crushon:'#e17055', rolechar:'#54a0ff', characterai:'#00cec9', seaart:'#ffeaa7', unknown:'#888' };
    const allComps = allAdsData.map(d => d.competitor).filter(Boolean);
    const agComps = agData.map(d => d.competitor).filter(Boolean);
    const mergedComps = [...new Set([...comps, ...allComps, ...agComps])];

    // 当前竞品过滤
    const filtered = activeComp === 'all' ? allAdsData : allAdsData.filter(d => d.competitor === activeComp);
    const ads = filtered.flatMap(d => (d.data || []).map(a => ({ ...a, competitor: d.competitor })));

    // 统计
    const totalAds = ads.length;
    const avgPutDays = ads.length ? Math.round(ads.reduce((s,a)=>s+(a.put_days||0),0)/ads.length) : 0;
    const totalPlays = ads.reduce((s,a)=>s+(a.play_count||0),0);
    const avgCpm = ads.length ? (ads.reduce((s,a)=>s+(a.min_cpm||0),0)/ads.length).toFixed(2) : '—';

    // Top 素材（按 hot_value 排序）
    const topAds = [...ads].sort((a,b)=>(b.hot_value||0)-(a.hot_value||0)).slice(0,10);

    // 投放时长分布（桶：1-7, 8-14, 15-30, 30+）
    const buckets = {'1-7天':0,'8-14天':0,'15-30天':0,'30天+':0};
    ads.forEach(a => {
        const d = a.put_days||0;
        if (d<=7) buckets['1-7天']++;
        else if (d<=14) buckets['8-14天']++;
        else if (d<=30) buckets['15-30天']++;
        else buckets['30天+']++;
    });
    const maxBucket = Math.max(...Object.values(buckets), 1);
    const bucketBars = Object.entries(buckets).map(([label, count]) => {
        const h = Math.round((count/maxBucket)*60);
        return `<div style="display:flex;flex-direction:column;align-items:center;gap:6px;flex:1;">
            <span style="font-size:11px;color:#7673ff;font-weight:700;">${count}</span>
            <div style="width:100%;display:flex;align-items:flex-end;height:60px;">
                <div style="width:100%;height:${h}px;background:linear-gradient(180deg,#7673ff,rgba(118,115,255,0.3));border-radius:4px 4px 0 0;transition:height 0.4s;"></div>
            </div>
            <span style="font-size:10px;color:#8b8e9f;">${label}</span>
        </div>`;
    }).join('');

    // CTA 分布
    const ctaCount = {};
    ads.forEach(a => { if(a.button_text) ctaCount[a.button_text]=(ctaCount[a.button_text]||0)+1; });
    const ctaEntries = Object.entries(ctaCount).sort((a,b)=>b[1]-a[1]).slice(0,5);
    const maxCta = ctaEntries[0]?.[1]||1;
    const ctaBars = ctaEntries.map(([label,count])=>`
        <div style="margin-bottom:10px;">
            <div style="display:flex;justify-content:space-between;font-size:11px;margin-bottom:3px;">
                <span style="color:#e0e0e0;">${label}</span><span style="color:#ff9f43;">${count}</span>
            </div>
            <div style="height:5px;background:rgba(255,255,255,0.06);border-radius:3px;">
                <div style="width:${Math.round(count/maxCta*100)}%;height:100%;background:linear-gradient(90deg,#ff9f43,#ff6b9d);border-radius:3px;"></div>
            </div>
        </div>`).join('');

    // 竞品切换 Tab
    const compTabs = [...allComps].map(c => {
        const label = c.replace('_',' ').toUpperCase();
        const color = COMP_COLORS[c] || '#888';
        const isActive = activeComp === c;
        return `<a href="/adboard?comp=${c}" style="
            padding:7px 16px; border-radius:20px; font-size:12px; font-weight:600;
            text-decoration:none; transition:0.2s; white-space:nowrap;
            background:${isActive ? color : 'rgba(255,255,255,0.04)'};
            color:${isActive ? '#fff' : '#8b8e9f'};
            border:1px solid ${isActive ? color : 'rgba(255,255,255,0.08)'};
        ">${label}</a>`;
    }).join('');

    // Top 素材列表
    const topRows = topAds.map((ad, i) => {
        const play = ad.play_count||0;
        const playLabel = play>=1e6?`${(play/1e6).toFixed(1)}M`:play>=1e3?`${(play/1e3).toFixed(0)}K`:play;
        const color = COMP_COLORS[ad.competitor]||'#888';
        const hotW = Math.min(100, Math.round((ad.hot_value||0)/9999*100));
        return `<div style="display:flex;align-items:center;gap:12px;padding:10px 0;border-bottom:1px solid rgba(255,255,255,0.04);">
            <span style="font-size:11px;color:#555;width:18px;flex-shrink:0;">${i+1}</span>
            <div style="flex:1;min-width:0;">
                <div style="font-size:12px;color:#e0e0e0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-bottom:5px;">${ad.desc||'—'}</div>
                <div style="display:flex;align-items:center;gap:8px;">
                    <span style="font-size:10px;color:${color};font-weight:700;">${(ad.competitor||'').toUpperCase()}</span>
                    <span style="font-size:10px;color:#8b8e9f;">投放${ad.put_days||0}天</span>
                    <span style="font-size:10px;color:#8b8e9f;">CPM $${ad.min_cpm||'—'}</span>
                    <div style="flex:1;height:3px;background:rgba(255,255,255,0.06);border-radius:2px;">
                        <div style="width:${hotW}%;height:100%;background:${color};border-radius:2px;"></div>
                    </div>
                    <span style="font-size:10px;color:${color};font-weight:700;flex-shrink:0;">🔥${ad.hot_value||0}</span>
                </div>
            </div>
            <div style="text-align:right;flex-shrink:0;">
                <div style="font-size:12px;color:#fff;font-weight:700;">${playLabel}</div>
                <div style="font-size:10px;color:#8b8e9f;">播放量</div>
            </div>
        </div>`;
    }).join('');

    // 竞品总览卡片
    const compCards = allAdsData.map(d => {
        const c = d.competitor;
        const color = COMP_COLORS[c]||'#888';
        const cadsList = d.data||[];
        const totalPlay = cadsList.reduce((s,a)=>s+(a.play_count||0),0);
        const avgDays = cadsList.length ? Math.round(cadsList.reduce((s,a)=>s+(a.put_days||0),0)/cadsList.length) : 0;
        const topHot = [...cadsList].sort((a,b)=>(b.hot_value||0)-(a.hot_value||0))[0];
        return `<div style="background:#1a1d2e;border:1px solid ${color}33;border-radius:14px;padding:16px;border-top:3px solid ${color};">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;">
                <span style="font-size:13px;font-weight:800;color:${color};">${c.replace('_',' ').toUpperCase()}</span>
                <span style="font-size:10px;color:#555;">${d.note==='mock data'?'📝 模拟数据':'📡 真实数据'}</span>
            </div>
            <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-bottom:12px;">
                <div>
                    <div style="font-size:18px;font-weight:800;color:#fff;">${cadsList.length}</div>
                    <div style="font-size:10px;color:#8b8e9f;">素材总量</div>
                </div>
                <div>
                    <div style="font-size:18px;font-weight:800;color:#fff;">${totalPlay>=1e6?(totalPlay/1e6).toFixed(1)+'M':totalPlay>=1e3?(totalPlay/1e3).toFixed(0)+'K':totalPlay}</div>
                    <div style="font-size:10px;color:#8b8e9f;">总播放量</div>
                </div>
                <div>
                    <div style="font-size:18px;font-weight:800;color:#fff;">${avgDays}天</div>
                    <div style="font-size:10px;color:#8b8e9f;">平均投放时长</div>
                </div>
                <div>
                    <div style="font-size:18px;font-weight:800;color:${color};">${topHot?(topHot.hot_value||0):'—'}</div>
                    <div style="font-size:10px;color:#8b8e9f;">最高热度值</div>
                </div>
            </div>
            ${topHot?`<div style="font-size:10px;color:#8b8e9f;border-top:1px solid rgba(255,255,255,0.05);padding-top:10px;line-height:1.5;overflow:hidden;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;">🎯 ${topHot.desc||''}</div>`:''}
        </div>`;
    }).join('');

    // ── AppGrowing 概览区块 ──
    const agFiltered = activeComp === 'all' ? agData : agData.filter(d => d.competitor === activeComp);

    // 生成策略推论
    function genStrategyInsights(ag) {
        const ov = ag.overview || {};
        const media = ag.media_breakdown || [];
        const regions = ag.region_breakdown || [];
        const insights = [];

        // 主力媒体判断
        const topMedia = media.slice(0, 3);
        const hasAdMob = media.find(m => m.media === 'AdMob');
        const hasMeta = media.find(m => ['Facebook','Instagram','Messenger','Facebook (FAN)','Threads'].includes(m.media));
        const metaShare = media.filter(m => ['Facebook','Instagram','Messenger','Facebook (FAN)','Threads'].includes(m.media))
            .reduce((s, m) => s + (m.share || 0), 0);
        const hasTikTok = media.find(m => m.media === 'TikTok');

        if (metaShare > 50) insights.push(`Meta 系媒体占比 ${metaShare.toFixed(1)}%，是核心买量渠道，重点预算在 FB/IG/Messenger 三端联投`);
        if (hasAdMob && hasAdMob.share > 15) insights.push(`AdMob 占比 ${hasAdMob.share}%，存在大量应用内广告投放，用户触达延伸至第三方 App 内`);
        if (hasTikTok && hasTikTok.share < 1) insights.push(`TikTok 占比极低（${hasTikTok.share}%），短视频渠道仍是蓝海，尚未重点押注`);
        if (!hasTikTok) insights.push(`未见 TikTok 投放数据，短视频渠道存在明显空白`);

        // 地区策略
        const usRegion = regions.find(r => r.region === '美国' || r.region === 'US');
        if (usRegion && usRegion.share > 30) insights.push(`美国市场占比 ${usRegion.share}%，高度依赖单一市场，欧洲法德英作为次要市场在跟进`);
        const topRegionShare = regions.slice(0, 3).reduce((s, r) => s + (r.share || 0), 0);
        if (topRegionShare > 50) insights.push(`Top 3 地区集中度 ${topRegionShare.toFixed(1)}%，投放策略尚未全球化铺量`);

        // 投放规模
        if (ov.total_ads > 100000) insights.push(`广告总量破 ${Math.round(ov.total_ads/10000)}万，投放持续性强，具备成熟的买量体系`);
        if (ov.last_7d_ads_pct > 30) insights.push(`近7天广告数环比 +${ov.last_7d_ads_pct}%，当前处于加速投放阶段`);
        if (ov.media_count > 15) insights.push(`覆盖 ${ov.media_count} 个媒体渠道，多渠道分散投放，降低单一平台依赖风险`);

        return insights;
    }

    const strategyBlocks = agFiltered.map(ag => {
        const color = COMP_COLORS[ag.competitor] || '#7673ff';
        const insights = genStrategyInsights(ag);
        if (!insights.length) return '';
        const insightItems = insights.map((s, i) => `
            <div style="display:flex;gap:10px;padding:10px 0;border-bottom:1px solid rgba(255,255,255,0.04);">
                <span style="color:${color};font-size:13px;flex-shrink:0;font-weight:700;">${i+1}</span>
                <span style="font-size:12px;color:#d0d0d0;line-height:1.6;">${s}</span>
            </div>`).join('');
        const modalId = `modal-${ag.competitor}`;
        const tickerId = `ticker-${ag.competitor}`;
        const insightsJson = JSON.stringify(insights).replace(/`/g, '\\`').replace(/<\//g, '<\\/');
        return `
        <div style="grid-column:span 4;">
            <div onclick="document.getElementById('${modalId}').style.display='flex'"
                style="display:flex;align-items:center;gap:12px;background:#0e1420;border:1px solid ${color}33;border-radius:12px;padding:12px 18px;cursor:pointer;transition:border-color 0.2s;overflow:hidden;"
                onmouseover="this.style.borderColor='${color}88'" onmouseout="this.style.borderColor='${color}33'">
                <span style="font-size:16px;flex-shrink:0;">🧠</span>
                <div style="flex-shrink:0;">
                    <span style="font-size:12px;font-weight:700;color:${color};">${ag.app_name || ag.competitor.toUpperCase()}</span>
                    <span style="font-size:11px;color:#555;margin-left:8px;">投放策略推论 · ${insights.length} 条</span>
                </div>
                <div style="flex:1;min-width:0;overflow:hidden;height:20px;position:relative;">
                    <div id="${tickerId}" style="position:absolute;left:12px;right:0;font-size:11px;color:#8b8e9f;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;transition:opacity 0.4s,transform 0.4s;"></div>
                </div>
                <span style="font-size:10px;color:#555;flex-shrink:0;">${ag.snapshotAt || ag.fetchedAt} ↗</span>
            </div>
            <script>
            (function(){
                const items = ${insightsJson};
                const el = document.getElementById('${tickerId}');
                let idx = 0;
                function show(i, animate) {
                    if (animate) {
                        el.style.opacity = '0';
                        el.style.transform = 'translateY(-8px)';
                        setTimeout(() => {
                            el.textContent = items[i];
                            el.style.transition = 'opacity 0.4s, transform 0.4s';
                            el.style.opacity = '1';
                            el.style.transform = 'translateY(0)';
                        }, 400);
                    } else {
                        el.textContent = items[i];
                        el.style.opacity = '1';
                        el.style.transform = 'translateY(0)';
                    }
                }
                show(0, false);
                setInterval(() => { idx = (idx + 1) % items.length; show(idx, true); }, 3000);
            })();
            </script>
            <!-- 全屏弹窗 -->
            <div id="${modalId}" onclick="if(event.target===this)this.style.display='none'"
                style="display:none;position:fixed;inset:0;background:rgba(0,0,0,0.85);z-index:9999;align-items:center;justify-content:center;padding:40px;">
                <div style="background:#111827;border:1px solid ${color}44;border-radius:20px;padding:32px;max-width:700px;width:100%;max-height:80vh;overflow-y:auto;position:relative;">
                    <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:24px;">
                        <div>
                            <div style="font-size:16px;font-weight:800;color:${color};">🧠 ${ag.app_name || ag.competitor.toUpperCase()}</div>
                            <div style="font-size:11px;color:#555;margin-top:4px;">投放策略推论 · 基于 AppGrowing · ${ag.snapshotAt || ag.fetchedAt}</div>
                        </div>
                        <span onclick="document.getElementById('${modalId}').style.display='none'"
                            style="cursor:pointer;color:#555;font-size:20px;padding:4px 10px;border-radius:8px;background:rgba(255,255,255,0.05);">✕</span>
                    </div>
                    ${insightItems}
                </div>
            </div>
        </div>`;
    }).join('');

    const agBlocks = agFiltered.map(ag => {
        const ov = ag.overview || {};
        const color = COMP_COLORS[ag.competitor] || '#7673ff';
        const mediaTop5 = (ag.media_breakdown || []).slice(0, 5);
        const maxMedia = mediaTop5[0]?.ads || 1;
        const regionTop5 = (ag.region_breakdown || []).slice(0, 5);
        const maxRegion = regionTop5[0]?.ads || 1;

        const mediaBars = mediaTop5.map(m => `
            <div style="margin-bottom:8px;">
                <div style="display:flex;justify-content:space-between;font-size:11px;margin-bottom:3px;">
                    <span style="color:#e0e0e0;">${m.media}</span>
                    <span style="color:${color};">${m.ads.toLocaleString()} <span style="color:#555">${m.share}%</span></span>
                </div>
                <div style="height:4px;background:rgba(255,255,255,0.06);border-radius:2px;">
                    <div style="width:${Math.round(m.ads/maxMedia*100)}%;height:100%;background:${color};border-radius:2px;opacity:0.85;"></div>
                </div>
            </div>`).join('');

        const regionBars = regionTop5.map(r => `
            <div style="margin-bottom:8px;">
                <div style="display:flex;justify-content:space-between;font-size:11px;margin-bottom:3px;">
                    <span style="color:#e0e0e0;">${r.region}</span>
                    <span style="color:#00d4aa;">${r.ads.toLocaleString()} <span style="color:#555">${r.share}%</span></span>
                </div>
                <div style="height:4px;background:rgba(255,255,255,0.06);border-radius:2px;">
                    <div style="width:${Math.round(r.ads/maxRegion*100)}%;height:100%;background:#00d4aa;border-radius:2px;opacity:0.85;"></div>
                </div>
            </div>`).join('');

        return `
        <div style="grid-column:span 4;background:#0e1420;border:1px solid ${color}33;border-radius:16px;padding:20px;border-left:4px solid ${color};">
            <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:20px;flex-wrap:wrap;gap:12px;">
                <div style="display:flex;align-items:center;gap:12px;">
                    <span style="font-size:14px;font-weight:800;color:${color};">${ag.app_name || ag.competitor.toUpperCase()}</span>
                    <span style="font-size:10px;color:#555;background:rgba(255,255,255,0.04);padding:3px 8px;border-radius:6px;">via ${ag.source || 'AppGrowing'}</span>
                    <span style="font-size:10px;color:#555;">${ag.period || ''} · 抓取于 ${ag.fetchedAt}</span>
                </div>
                <div style="display:flex;gap:20px;flex-wrap:wrap;">
                    <div style="text-align:center;">
                        <div style="font-size:20px;font-weight:800;color:#fff;">${(ov.total_ads||0).toLocaleString()}</div>
                        <div style="font-size:10px;color:#8b8e9f;">广告总数</div>
                    </div>
                    <div style="text-align:center;">
                        <div style="font-size:20px;font-weight:800;color:${color};">${(ov.last_7d_ads||0).toLocaleString()}</div>
                        <div style="font-size:10px;color:#8b8e9f;">近7天广告 <span style="color:${(ov.last_7d_ads_pct||0)>0?'#00d4aa':'#ff6b6b'}">+${ov.last_7d_ads_pct||0}%</span></div>
                    </div>
                    <div style="text-align:center;">
                        <div style="font-size:20px;font-weight:800;color:#fff;">${(ov.last_7d_creatives||0).toLocaleString()}</div>
                        <div style="font-size:10px;color:#8b8e9f;">近7天素材 <span style="color:${(ov.last_7d_creatives_pct||0)>0?'#00d4aa':'#ff6b6b'}">+${ov.last_7d_creatives_pct||0}%</span></div>
                    </div>
                    <div style="text-align:center;">
                        <div style="font-size:16px;font-weight:700;color:#fff;">${ov.regions_count||0} 地区 / ${ov.media_count||0} 媒体</div>
                        <div style="font-size:10px;color:#8b8e9f;">投放范围 · ${ov.first_seen||'—'} ~ ${ov.last_seen||'—'}</div>
                    </div>
                </div>
            </div>
            <div style="display:grid;grid-template-columns:1fr 1fr;gap:24px;margin-bottom:20px;">
                <div>
                    <div style="font-size:11px;color:#8b8e9f;text-transform:uppercase;letter-spacing:1px;margin-bottom:12px;font-weight:600;">📡 媒体投放 Top 5</div>
                    ${mediaBars}
                </div>
                <div>
                    <div style="font-size:11px;color:#8b8e9f;text-transform:uppercase;letter-spacing:1px;margin-bottom:12px;font-weight:600;">🌍 地区投放 Top 5</div>
                    ${regionBars}
                </div>
            </div>
        </div>
        ${(() => {
            const creative = ag.creative_ratio || [];
            const influencers = ag.influencer_breakdown || [];
            if (!creative.length && !influencers.length) return '';
            const maxCreative = creative[0]?.share || 1;
            const creativeBars = creative.map(c => `
                <div style="display:flex;align-items:center;gap:10px;margin-bottom:10px;">
                    <span style="font-size:12px;color:#e0e0e0;width:100px;flex-shrink:0;">${c.ratio}</span>
                    <div style="flex:1;height:5px;background:rgba(255,255,255,0.06);border-radius:3px;">
                        <div style="width:${Math.round(c.share/maxCreative*100)}%;height:100%;background:linear-gradient(90deg,${color},rgba(118,115,255,0.35));border-radius:3px;"></div>
                    </div>
                    <span style="font-size:12px;color:${color};width:44px;text-align:right;flex-shrink:0;font-weight:600;">${c.share}%</span>
                </div>`).join('');
            const infRows = influencers.map(inf => {
                const profileUrl = `https://www.tiktok.com/@${inf.handle}`;
                const fans = inf.followers >= 10000 ? (inf.followers/10000).toFixed(1)+'万' : inf.followers > 0 ? inf.followers : '—';
                return `<div style="display:flex;align-items:center;gap:10px;padding:9px 0;border-bottom:1px solid rgba(255,255,255,0.04);">
                    <a href="${profileUrl}" target="_blank" style="flex:1;font-size:12px;color:#e0e0e0;text-decoration:none;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;"
                        onmouseover="this.style.color='${color}'" onmouseout="this.style.color='#e0e0e0'">@${inf.handle}</a>
                    <span style="font-size:11px;color:#555;flex-shrink:0;width:40px;text-align:right;">${fans}</span>
                    <span style="font-size:11px;color:#8b8e9f;flex-shrink:0;width:36px;text-align:right;">${inf.ad_count} 条</span>
                    <span style="font-size:12px;color:#ff9f43;font-weight:700;flex-shrink:0;width:44px;text-align:right;">${inf.share}%</span>
                </div>`;
            }).join('');
            return `
            <div style="display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-top:16px;">
                ${creative.length ? `
                <div style="background:#1a1d2e;border:1px solid rgba(255,255,255,0.06);border-radius:16px;padding:20px;">
                    <div style="font-size:12px;color:#8b8e9f;text-transform:uppercase;letter-spacing:1px;margin-bottom:18px;font-weight:600;">📐 素材尺寸比例</div>
                    ${creativeBars}
                </div>` : ''}
                ${influencers.length ? `
                <div style="background:#1a1d2e;border:1px solid rgba(255,255,255,0.06);border-radius:16px;padding:20px;">
                    <div style="font-size:12px;color:#8b8e9f;text-transform:uppercase;letter-spacing:1px;margin-bottom:4px;font-weight:600;">🤝 合作达人 <span style="color:#555;font-weight:400;font-size:11px;">共 ${ag.influencer_total||influencers.length} 人</span></div>
                    <div style="font-size:10px;color:#444;margin-bottom:14px;">点击达人名跳转 TikTok 主页</div>
                    <div style="display:flex;justify-content:flex-end;gap:10px;margin-bottom:6px;font-size:10px;color:#555;">
                        <span style="width:40px;text-align:right;">粉丝</span>
                        <span style="width:36px;text-align:right;">广告数</span>
                        <span style="width:44px;text-align:right;">占比</span>
                    </div>
                    ${infRows}
                </div>` : ''}
            </div>`;
        })()}`;
    }).join('');

    const body = `
    <style>
        .ab-grid { display:grid; grid-template-columns:repeat(4,1fr); gap:16px; padding:24px; }
        .ab-card { background:#1a1d2e; border:1px solid rgba(255,255,255,0.06); border-radius:16px; padding:20px; }
        .ab-card.span2 { grid-column:span 2; }
        .ab-card.span4 { grid-column:span 4; }
        .stat-value { font-size:26px; font-weight:800; color:#fff; margin:6px 0 2px; }
        .stat-label { font-size:11px; color:#8b8e9f; text-transform:uppercase; letter-spacing:0.5px; }
    </style>

    <div class="ab-grid">
        ${strategyBlocks}
        ${agBlocks}
        <!-- 统计卡片（仅 pipiads 有数据时显示） -->
        ${totalAds > 0 ? `
        <div class="ab-card">
            <div class="stat-label">PiPiAds 素材</div>
            <div class="stat-value">${totalAds}</div>
            <div style="font-size:11px;color:#8b8e9f;">当前筛选范围</div>
        </div>
        <div class="ab-card">
            <div class="stat-label">总播放量</div>
            <div class="stat-value">${totalPlays>=1e6?(totalPlays/1e6).toFixed(1)+'M':totalPlays>=1e3?(totalPlays/1e3).toFixed(0)+'K':totalPlays}</div>
            <div style="font-size:11px;color:#8b8e9f;">累计曝光</div>
        </div>
        <div class="ab-card">
            <div class="stat-label">平均投放天数</div>
            <div class="stat-value">${avgPutDays}<span style="font-size:14px;color:#8b8e9f;"> 天</span></div>
            <div style="font-size:11px;color:#8b8e9f;">素材平均存活</div>
        </div>
        <div class="ab-card">
            <div class="stat-label">平均 CPM</div>
            <div class="stat-value">$${avgCpm}</div>
            <div style="font-size:11px;color:#8b8e9f;">最低出价均值</div>
        </div>` : ''}

        ${totalAds > 0 ? `
        <!-- 投放时长分布 -->
        <div class="ab-card span2">
            <div style="font-size:12px;color:#8b8e9f;text-transform:uppercase;letter-spacing:1px;margin-bottom:16px;font-weight:600;">⏱ 投放时长分布</div>
            <div style="display:flex;align-items:flex-end;gap:8px;height:90px;">
                ${bucketBars}
            </div>
        </div>

        <!-- CTA 分布 -->
        <div class="ab-card span2">
            <div style="font-size:12px;color:#8b8e9f;text-transform:uppercase;letter-spacing:1px;margin-bottom:16px;font-weight:600;">🖱 CTA 文案分布</div>
            ${ctaBars || '<div style="color:#555;font-size:12px;">暂无数据</div>'}
        </div>

        <!-- Top 素材 -->
        <div class="ab-card span4">
            <div style="font-size:12px;color:#8b8e9f;text-transform:uppercase;letter-spacing:1px;margin-bottom:4px;font-weight:600;">🔥 热度 Top 素材</div>
            ${topRows || '<div style="color:#555;font-size:12px;padding:20px 0;">暂无数据</div>'}
        </div>` : ''}
    </div>`;

    res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
    res.end(getLayout(body, 'adboard', dbTotal, progress, activeComp, mergedComps, dbTotal));
}

// ── 角色宇宙页 ────────────────────────────────────────────────────────────────
const VIZ_PATH = '/Users/cuishijie/.openclaw/workspace/diting/resources/viz/3d_map.html';
const VIZ_GEN  = '/Users/cuishijie/.openclaw/workspace/diting/scripts/vec_3d_viz.py';
const VENV_PY  = '/Users/cuishijie/.openclaw/workspace/diting/.venv/bin/python3';

function renderUniversePage(res, competitors, totalBots, progress, activeComp) {
    const { spawn } = require('child_process');
    const vizExists = fs.existsSync(VIZ_PATH);
    const vizMtime  = vizExists ? fs.statSync(VIZ_PATH).mtimeMs : 0;
    const ageMin    = (Date.now() - vizMtime) / 60000;

    // 判断是否需要重新生成（文件不存在或超过 60 分钟）
    const needRegen = !vizExists || ageMin > 60;

    const sidebarLinks = competitors.map(c =>
        `<a href="/?comp=${c}" class="nav-item">● ${c}</a>`
    ).join('');

    const genBtn = `<button id="regen-btn" onclick="regenViz()" style="
        background:rgba(118,115,255,0.15);border:1px solid rgba(118,115,255,0.3);
        color:#a0a0ff;border-radius:8px;padding:6px 14px;font-size:12px;cursor:pointer;">
        🔄 重新生成
    </button>`;

    const lastUpdate = vizExists
        ? `<span style="font-size:11px;color:#555;">上次生成: ${new Date(vizMtime).toLocaleString('zh-CN')}</span>`
        : `<span style="font-size:11px;color:#ff6b6b;">尚未生成</span>`;

    const iframeOrMsg = vizExists
        ? `<iframe id="viz-frame" src="/viz/3d_map.html" style="width:100%;height:calc(100vh - 160px);border:none;border-radius:16px;background:#1f2233;"></iframe>`
        : `<div style="display:flex;align-items:center;justify-content:center;height:400px;color:#555;flex-direction:column;gap:16px;">
               <span style="font-size:48px;">🌌</span>
               <span>点击「重新生成」构建三维角色宇宙</span>
           </div>`;

    const body = `
    <div style="padding:0 24px 24px;">
        <div style="display:flex;align-items:center;gap:16px;margin-bottom:20px;flex-wrap:wrap;">
            <div>
                <h2 style="margin:0;font-size:20px;font-weight:800;color:#fff;">🌌 向量图</h2>
                <p style="margin:4px 0 0;font-size:12px;color:#8b8e9f;">UMAP 三维语义空间 · ${totalBots.toLocaleString()} 个角色 · 颜色 = 语义位置</p>
            </div>
            <div style="flex:1;"></div>
            ${lastUpdate}
            ${genBtn}
            <div id="gen-status" style="font-size:12px;color:#00d4aa;display:none;">⏳ 生成中，约 30 秒...</div>
        </div>
        <div id="viz-container">
            ${iframeOrMsg}
        </div>
    </div>
    <script>
    function regenViz() {
        const btn = document.getElementById('regen-btn');
        const status = document.getElementById('gen-status');
        btn.disabled = true; btn.style.opacity = '0.5';
        status.style.display = 'inline';
        fetch('/api/vec-regen', { method: 'POST' })
            .then(r => r.json())
            .then(d => {
                if (d.ok) {
                    // 轮询完成
                    const poll = setInterval(() => {
                        fetch('/api/vec-regen-status')
                            .then(r => r.json())
                            .then(s => {
                                if (s.done) {
                                    clearInterval(poll);
                                    status.textContent = '✅ 完成！';
                                    setTimeout(() => location.reload(), 800);
                                }
                            });
                    }, 2000);
                }
            });
    }
    </script>`;

    const layout = getLayout(body, 'universe', totalBots, progress, activeComp, competitors, totalBots);
    res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
    res.end(layout);
}

// 静态服务：/viz/3d_map.html
// （在路由里已通过 /viz/ 前缀处理）

// viz 重新生成 API
let _vizGenerating = false;
let _vizDone = false;

// 在 server 创建之前注册这两个路由（在主 handler 里已被路由到，这里是单独函数）
// 实际注入在 server createServer handler 顶部 pathname 判断里

server.listen(PORT, '0.0.0.0', () => console.log("SERVER_SELECT_FIXED"));
