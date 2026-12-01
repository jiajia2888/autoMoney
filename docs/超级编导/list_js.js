const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const TOKEN = fs.readFileSync(path.join(__dirname, 'token.txt'), 'utf8').trim();

(async () => {
  const browser = await chromium.launch({ headless: true });
  const ctx = await browser.newContext();
  const page = await ctx.newPage();
  const js = new Set();
  page.on('response', (r) => {
    const u = r.url();
    if (u.endsWith('.js')) js.add(u);
  });
  await page.goto('https://web.superdir.cn/', { waitUntil: 'domcontentloaded' });
  await page.evaluate((t) => localStorage.setItem('configToken', t), TOKEN);
  await page.goto('https://web.superdir.cn/#/digital/voice/conf', { waitUntil: 'networkidle' });
  await page.waitForTimeout(4000);

  const list = [...js];
  fs.writeFileSync(path.join(__dirname, 'voice_chunks.txt'), list.join('\n'));
  console.log('js 文件数:', list.length);
  for (const u of list) console.log('  ', u.replace('https://web.superdir.cn/', ''));
  await browser.close();
})();
