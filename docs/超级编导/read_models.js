const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const TOKEN = fs.readFileSync(path.join(__dirname, 'token.txt'), 'utf8').trim();

(async () => {
  const browser = await chromium.launch({ headless: true });
  const ctx = await browser.newContext();
  const page = await ctx.newPage();
  await page.goto('https://web.superdir.cn/', { waitUntil: 'domcontentloaded' });
  await page.evaluate((t) => localStorage.setItem('configToken', t), TOKEN);
  await page.goto('https://web.superdir.cn/#/digital/voice/conf', { waitUntil: 'networkidle' });
  await page.waitForTimeout(3000);
  await page.keyboard.press('Escape').catch(() => {});

  const info = await page.evaluate(() => {
    const out = { radios: [], langs: [] };
    document.querySelectorAll('.ant-radio-wrapper').forEach((w) => {
      const t = (w.innerText || '').trim();
      const inp = w.querySelector('input');
      out.radios.push({ text: t, value: inp ? inp.value : null, checked: inp ? inp.checked : null });
    });
    return out;
  });
  console.log(JSON.stringify(info, null, 1));
  await browser.close();
})();
