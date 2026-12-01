const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const TOKEN = fs.readFileSync(path.join(__dirname, 'token.txt'), 'utf8').trim();
const OUT = path.join(__dirname, 'shots');
const AUDIO = path.join(__dirname, 'audio', 'train_15s.mp3');
const VOICE_NAME = process.argv[2] || '测试音色A';
const DRY = process.argv.includes('--dry');   // 只填表不提交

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

  page.on('request', (r) => {
    const u = r.url();
    if (u.includes('/voice_cloning/create')) {
      console.log('\n===================== CREATE 请求 =====================');
      console.log('URL:', u);
      console.log('HEADERS:', JSON.stringify(r.headers(), null, 1).slice(0, 500));
      console.log('BODY:', r.postData());
      console.log('======================================================\n');
    }
  });
  page.on('response', async (r) => {
    if (r.url().includes('/voice_cloning/create')) {
      const t = await r.text().catch(() => '');
      console.log('>>> CREATE 响应:', r.status(), t.slice(0, 500));
    }
  });

  await page.goto('https://web.superdir.cn/', { waitUntil: 'domcontentloaded' });
  await page.evaluate((t) => localStorage.setItem('configToken', t), TOKEN);
  await page.goto('https://web.superdir.cn/#/digital/voice/conf', { waitUntil: 'networkidle' });
  await page.waitForTimeout(2500);
  await page.keyboard.press('Escape').catch(() => {});
  await page.waitForTimeout(500);

  await page.fill('#name', VOICE_NAME);
  await page.getByText('模型二(推荐)', { exact: false }).first().click({ timeout: 5000 }).catch(() => {});
  await page.waitForTimeout(300);

  console.log('[上传]', path.basename(AUDIO));
  await page.locator('input[type=file]').first().setInputFiles(AUDIO);
  await page.waitForTimeout(7000);

  // 选语种：antd radio，点"中文"那一项（避开后面的试听按钮）
  console.log('[语种] 选择中文');
  const zhRadio = page.locator('.ant-radio-wrapper').filter({ hasText: /^中文$/ }).first();
  if (await zhRadio.count()) {
    await zhRadio.click({ timeout: 5000 }).catch((e) => console.log('      点击失败:', e.message.split('\n')[0]));
    console.log('      已点中文 radio');
  } else {
    const alt = page.getByText('中文', { exact: true }).first();
    if (await alt.count()) await alt.click({ timeout: 5000 }).catch(() => {});
    console.log('      用文本兜底点击');
  }
  await page.waitForTimeout(800);

  // 勾选协议
  console.log('[协议] 勾选');
  const cb = page.locator('input[type=checkbox]').first();
  if (await cb.count()) {
    await cb.check({ force: true }).catch(async () => {
      await page.getByText('我已阅读并同意', { exact: false }).first().click({ force: true }).catch(() => {});
    });
  }
  await page.waitForTimeout(500);
  await page.screenshot({ path: path.join(OUT, 'before_submit.png') });

  if (DRY) {
    console.log('[dry-run] 不提交');
    await page.waitForTimeout(2000);
    await browser.close();
    return;
  }

  // 点开始克隆
  console.log('[提交] 点击开始克隆');
  const submit = page.getByText('开始克隆', { exact: true }).first();
  await submit.click({ timeout: 8000 }).catch(async (e) => {
    console.log(' 点击失败:', e.message.split('\n')[0]);
    const b = await submit.boundingBox();
    if (b) await page.mouse.click(b.x + b.width / 2, b.y + b.height / 2);
  });

  await page.waitForTimeout(8000);
  await page.screenshot({ path: path.join(OUT, 'after_submit.png') });
  console.log('URL:', page.url());

  const txt = await page.evaluate(() => document.body.innerText.replace(/\n+/g, ' | ').slice(0, 400));
  console.log('页面:', txt);

  await page.waitForTimeout(3000);
  await browser.close();
})();
