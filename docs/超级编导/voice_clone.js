const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

/**
 * 超级编导 · 声音克隆一键脚本
 *
 * 用法:
 *   node voice_clone.js --file <音频> --name <名称> [--model 2|3|9] [--lang zh] [--dry]
 *
 *   --model 2=模型一  3=模型二(推荐)  9=模型三      默认 3
 *   --lang  语种 code，如 zh / en / ja / zh-yue      默认 zh
 *   --dry   只上传填表不提交（不消耗算力点）
 */

const args = process.argv.slice(2);
const get = (k, d) => {
  const i = args.indexOf('--' + k);
  return i >= 0 && args[i + 1] && !args[i + 1].startsWith('--') ? args[i + 1] : d;
};
const has = (k) => args.includes('--' + k);

const FILE = get('file', path.join(__dirname, 'audio', 'train_15s.mp3'));
const NAME = get('name', '未命名音色');
const MODEL = String(get('model', '3'));
const LANG = get('lang', 'zh');
const DRY = has('dry');

const TOKEN = fs.readFileSync(path.join(__dirname, 'token.txt'), 'utf8').trim();
const MODELS = JSON.parse(fs.readFileSync(path.join(__dirname, 'voice_models.json'), 'utf8'));

const MODEL_LABEL = { '2': '模型一', '3': '模型二', '9': '模型三' };

if (!fs.existsSync(FILE)) {
  console.error('找不到音频文件:', FILE);
  process.exit(1);
}
const entry = (MODELS[MODEL] || []).find((x) => x.code === LANG);
if (!entry) {
  console.error(`模型 ${MODEL} 下没有语种 ${LANG}，可选:`,
    (MODELS[MODEL] || []).map((x) => x.code).join(' '));
  process.exit(1);
}

(async () => {
  console.log(`文件: ${path.basename(FILE)}`);
  console.log(`名称: ${NAME}`);
  console.log(`模型: ${MODEL_LABEL[MODEL]}  (model_type=${MODEL})`);
  console.log(`语种: ${entry.language}  (voice_model=${entry.voice_model})`);
  console.log(DRY ? '模式: dry-run 不提交\n' : '模式: 真实提交\n');

  const browser = await chromium.launch({
    headless: true,
    args: ['--disable-blink-features=AutomationControlled', '--no-sandbox'],
  });
  const ctx = await browser.newContext({
    userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36',
  });
  const page = await ctx.newPage();

  page.on('request', (r) => {
    if (r.url().includes('/voice_cloning/create')) {
      console.log('\n[CREATE]', r.postData());
    }
  });
  page.on('response', async (r) => {
    if (r.url().includes('/voice_cloning/create')) {
      const t = await r.text().catch(() => '');
      console.log('[CREATE 响应]', t.slice(0, 300));
    }
  });

  await page.goto('https://web.superdir.cn/', { waitUntil: 'domcontentloaded' });
  await page.evaluate((t) => localStorage.setItem('configToken', t), TOKEN);
  await page.goto('https://web.superdir.cn/#/digital/voice/conf', { waitUntil: 'networkidle' });
  await page.waitForTimeout(3000);
  await page.keyboard.press('Escape').catch(() => {});

  // 名称
  await page.fill('#name', NAME);
  console.log('[1] 名称已填');

  // 模型
  const modelEl = page.locator('.ant-radio-wrapper').filter({ hasText: new RegExp('^' + MODEL_LABEL[MODEL]) }).first();
  if (await modelEl.count()) {
    await modelEl.click({ timeout: 5000 }).catch(() => {});
    console.log('[2] 已选', MODEL_LABEL[MODEL]);
    await page.waitForTimeout(1200);
  } else {
    console.log('[2] !! 没找到模型选项');
  }

  // 语种：按 radio value = voice_model 精确点击
  const langInput = page.locator(`input[type=radio][value="${entry.voice_model}"]`).first();
  if (await langInput.count()) {
    await langInput.locator('xpath=..').click({ timeout: 5000 }).catch(async () => {
      await langInput.check({ force: true }).catch(() => {});
    });
    console.log('[3] 已选语种', entry.language);
  } else {
    console.log('[3] !! 没找到语种 radio value=', entry.voice_model);
  }
  await page.waitForTimeout(500);

  // 上传
  await page.locator('input[type=file]').first().setInputFiles(FILE);
  console.log('[4] 上传中 ...');
  await page.waitForTimeout(9000);

  // 协议
  const cb = page.locator('input[type=checkbox]').first();
  if (await cb.count()) {
    await cb.check({ force: true }).catch(() => {});
    console.log('[5] 已勾选协议');
  }

  if (DRY) {
    console.log('\n[dry-run] 结束，未提交');
    await browser.close();
    return;
  }

  // 提交
  const submit = page.getByText('开始克隆', { exact: true }).first();
  await submit.click({ timeout: 8000 }).catch(async (e) => {
    const b = await submit.boundingBox();
    if (b) await page.mouse.click(b.x + b.width / 2, b.y + b.height / 2);
    else console.log('!! 提交点击失败:', e.message.split('\n')[0]);
  });
  console.log('[6] 已提交，等待结果 ...');
  await page.waitForTimeout(8000);

  const txt = await page.evaluate(() => document.body.innerText.replace(/\n+/g, ' | ').slice(0, 300));
  console.log('\n页面状态:', txt);
  await browser.close();
})();
