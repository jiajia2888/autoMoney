const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const TOKEN = fs.readFileSync(path.join(__dirname, 'token.txt'), 'utf8').trim();
const OUT = path.join(__dirname, 'shots');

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

  await page.goto('https://web.superdir.cn/', { waitUntil: 'domcontentloaded' });
  await page.evaluate((t) => localStorage.setItem('configToken', t), TOKEN);
  await page.goto('https://web.superdir.cn/#/digital/voice', { waitUntil: 'networkidle' });
  await page.waitForTimeout(2000);
  await page.keyboard.press('Escape').catch(() => {});
  await page.waitForTimeout(500);

  // 用文本定位
  const target = page.getByText('克隆声音', { exact: true }).first();
  console.log('文本节点数量:', await page.getByText('克隆声音', { exact: true }).count());

  // 打印它是什么标签
  const tag = await target.evaluate((el) => el.tagName + ' / ' + (el.className || '').slice(0, 80)).catch(() => 'n/a');
  console.log('标签:', tag);

  await target.click({ timeout: 8000 }).catch(async (e) => {
    console.log('文本点击失败:', e.message.split('\n')[0]);
    const box = await target.boundingBox();
    console.log('boundingBox:', box);
    if (box) await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
  });

  await page.waitForTimeout(3500);
  console.log('URL:', page.url());
  await page.screenshot({ path: path.join(OUT, 'create_page2.png') });

  const info = await page.evaluate(() => {
    const inputs = [...document.querySelectorAll('input,textarea')].map((i) => ({
      tag: i.tagName, type: i.type, ph: i.placeholder, id: i.id,
      cls: (i.className || '').slice(0, 50),
    }));
    const txt = document.body.innerText.replace(/\n+/g, ' | ').slice(0, 800);
    return { inputs, txt };
  });
  console.log(JSON.stringify(info, null, 1));

  await page.waitForTimeout(1500);
  await browser.close();
})();
