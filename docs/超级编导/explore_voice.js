const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const TOKEN = fs.readFileSync(path.join(__dirname, 'token.txt'), 'utf8').trim();
const OUT = path.join(__dirname, 'shots');
if (!fs.existsSync(OUT)) fs.mkdirSync(OUT, { recursive: true });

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
    if (u.includes('/member/digital_person/') || u.includes('/member/oss')) {
      reqs.push({ method: r.method(), url: u, body: r.postData() });
    }
  });

  console.log('[1] 打开站点注入 token ...');
  await page.goto('https://web.superdir.cn/', { waitUntil: 'domcontentloaded', timeout: 60000 });
  await page.evaluate((t) => {
    localStorage.setItem('configToken', t);
  }, TOKEN);

  console.log('[2] 进入声音克隆页面 ...');
  const routes = ['#/digital/voice', '#/voice/clone', '#/digital/voiceClone'];
  let ok = false;
  for (const r of routes) {
    await page.goto('https://web.superdir.cn/' + r, { waitUntil: 'networkidle', timeout: 45000 }).catch(() => {});
    await page.waitForTimeout(2500);
    const txt = await page.evaluate(() => document.body.innerText.slice(0, 400)).catch(() => '');
    console.log(`   ${r} -> ${txt.replace(/\n/g, ' | ').slice(0, 150)}`);
    if (/克隆声音|声音名称|上传训练语料/.test(txt)) { ok = true; break; }
  }

  await page.screenshot({ path: path.join(OUT, 'voice_page.png'), fullPage: false });
  console.log('[3] 截图已保存, 命中页面:', ok);
  console.log('[4] 捕获请求:');
  for (const r of reqs) console.log('   ', r.method, r.url);
  console.log('URL:', page.url());

  // 保持打开，便于后续操作
  fs.writeFileSync(path.join(__dirname, 'browser_state.json'), JSON.stringify({ url: page.url() }, null, 2));
  await page.waitForTimeout(3000);
  await browser.close();
})();
