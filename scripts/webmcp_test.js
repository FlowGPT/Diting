const { chromium } = require('playwright');
(async () => {
  const browser = await chromium.launch({ headless: true });
  const page = await browser.newPage();
  try {
    await page.goto('https://www.polybuzz.ai/discover', { waitUntil: 'networkidle', timeout: 30000 });
    const content = await page.content();
    if (content.includes('chat/')) {
        console.log("SUCCESS_B:playwright_content_found");
    } else {
        console.log("FAIL_B:captcha_or_empty");
    }
  } catch (e) { console.log("FAIL_B:" + e.message); }
  await browser.close();
})();
