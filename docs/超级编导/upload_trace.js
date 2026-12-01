const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const TOKEN = fs.readFileSync(path.join(__dirname, 'token.txt'), 'utf8').trim();
const AUDIO = path.join(__dirname, 'audio', 'train_15s.mp3');

(async () => {
  const browser = await chromium.launch({ headless: true });
  const ctx = await browser.newContext();
  const page = await ctx.newPage();

  const watch = [
    '/member/oss/object/upload_region',
    '/member/oss/object/v2/upload_param',
    '/open/upload/tmp_callback',
  ];
  page.on('response', async (r) => {
    const u = r.url();
    if (watch.some((w) => u.includes(w))) {
      const body = await r.text().catch(() => '');
      console.log('\n>>>', r.request().method(), u.replace('https://api.superdir.cn', ''));
      console.log('    REQ:', (r.request().postData() || '').slice(0, 300));
      console.log('    RES:', body.slice(0, 600));
    }
  });

  await page.goto('https://web.superdir.cn/', { waitUntil: 'domcontentloaded' });
  await page.evaluate((t) => localStorage.setItem('configToken', t), TOKEN);
  await page.goto('https://web.superdir.cn/#/digital/voice/conf', { waitUntil: 'networkidle' });
  await page.waitForTimeout(3000);
  await page.keyboard.press('Escape').catch(() => {});

  console.log('[只上传，不提交克隆]');
  await page.locator('input[type=file]').first().setInputFiles(AUDIO);
  await page.waitForTimeout(9000);
  await browser.close();
})();
