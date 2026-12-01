const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const TOKEN = fs.readFileSync(path.join(__dirname, 'token.txt'), 'utf8').trim();

(async () => {
  const browser = await chromium.launch({ headless: true });
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await ctx.newPage();
  await page.goto('https://web.superdir.cn/', { waitUntil: 'domcontentloaded' });
  await page.evaluate((t) => localStorage.setItem('configToken', t), TOKEN);
  await page.goto('https://web.superdir.cn/#/digital/voice', { waitUntil: 'networkidle' });
  await page.waitForTimeout(4000);
  await page.keyboard.press('Escape').catch(() => {});
  await page.waitForTimeout(800);
  // 只截顶部区域，突出第一个音色
  await page.screenshot({ path: path.join(__dirname, 'shots', 'voice_result.png'), clip: { x: 170, y: 150, width: 1270, height: 420 } });
  console.log('ok');
  await browser.close();
})();
