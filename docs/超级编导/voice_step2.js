const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const TOKEN = fs.readFileSync(path.join(__dirname, 'token.txt'), 'utf8').trim();
const OUT = path.join(__dirname, 'shots');
const AUDIO = path.join(__dirname, 'audio', 'train_15s.mp3');
const VOICE_NAME = process.argv[2] || '测试音色A';

(async () => {
  const browser = await chromium.launch({
    headless: false,
    args: ['--disable-blink-features=AutomationControlled', '--no-sandbox'],
  });
  const ctx = await browser.newContext({
    viewport: { width: 1440, height: 900 },
    userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36',
  });
  const page = await ctx.newPage();

  const reqs = [];
  page.on('request', (r) => {
    const u = r.url();
    if (u.includes('/member/digital_person/') || u.includes('/member/oss') || u.includes('upload')) {
      reqs.push({ m: r.method(), u, b: (r.postData() || '').slice(0, 600) });
    }
  });
  page.on('response', async (r) => {
    const u = r.url();
    if (u.includes('/voice_cloning/create')) {
      const t = await r.text().catch(() => '');
      console.log('\n>>> create 响应:', r.status(), t.slice(0, 400));
    }
  });

  await page.goto('https://web.superdir.cn/', { waitUntil: 'domcontentloaded' });
  await page.evaluate((t) => localStorage.setItem('configToken', t), TOKEN);
  await page.goto('https://web.superdir.cn/#/digital/voice/conf', { waitUntil: 'networkidle' });
  await page.waitForTimeout(2500);
  await page.keyboard.press('Escape').catch(() => {});
  await page.waitForTimeout(500);

  console.log('[1] 填写名称:', VOICE_NAME);
  await page.fill('#name', VOICE_NAME);
  await page.waitForTimeout(300);

  // 选择模型二（推荐）
  const model2 = page.getByText('模型二(推荐)', { exact: false }).first();
  if (await model2.count()) {
    await model2.click({ timeout: 5000 }).catch(() => {});
    console.log('[2] 已选模型二');
    await page.waitForTimeout(300);
  }

  console.log('[3] 上传语料 ...');
  const fileInput = page.locator('input[type=file]').first();
  const n = await page.locator('input[type=file]').count();
  console.log('     file input 数量:', n);
  if (n > 0) {
    await fileInput.setInputFiles(AUDIO);
    await page.waitForTimeout(6000);
  } else {
    console.log('     !! 没找到 file input');
  }

  await page.screenshot({ path: path.join(OUT, 'uploaded.png') });
  console.log('[4] 截图 uploaded.png');

  console.log('\n[5] 捕获到的请求:');
  for (const r of reqs) console.log('  ', r.m, r.u, r.b ? '| body:' + r.b.slice(0, 200) : '');

  const txt = await page.evaluate(() => document.body.innerText.replace(/\n+/g, ' | ').slice(0, 600));
  console.log('\n页面文本:', txt);

  await page.waitForTimeout(2000);
  await browser.close();
})();
