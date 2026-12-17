/** Public search only. Separate temporary browser context per observation.
 * npm install --prefix /tmp/opencode/browser-audit puppeteer-core
 * NODE_PATH=/tmp/opencode/browser-audit/node_modules node lab13/scripts/collect_browser.cjs
 * No personal profile, account, CAPTCHA solving, or authenticated data.
 */
const puppeteer = require('puppeteer-core');
const fs = require('node:fs');
const path = require('node:path');
const base = path.resolve(__dirname, '..');
const queries = JSON.parse(fs.readFileSync(path.join(base, 'data/queries.json'), 'utf8'));
const pause = ms => new Promise(r => setTimeout(r, ms));
const limit = Number(process.env.QUERY_LIMIT || queries.length);
const systems = (process.env.SYSTEMS || 'google,brave').split(',');
const selected = queries.slice(0, limit);
const jobs = selected.map(q => ({q, run: 1}));
if (limit === queries.length) jobs.push(...['N01', 'I01', 'C01', 'P01', 'R01'].map(id => ({q:queries.find(q => q.id === id), run:2})));

async function collect(browser, system, q, run) {
  const stem = `${q.id}_${system}_${run}`;
  const output = path.join(base, 'evidence', stem + '.json');
  if (fs.existsSync(output)) return;
  const context = await browser.createBrowserContext();
  const page = await context.newPage();
  await page.setViewport({width:1440, height:1100});
  await page.setExtraHTTPHeaders({'Accept-Language':'ru-RU,ru;q=0.9'});
  const query = encodeURIComponent(q.query);
  const url = system === 'google'
    ? `https://www.google.com/search?q=${query}&hl=ru&gl=ru&udm=50`
    : `https://search.brave.com/search?q=${query}&source=web`;
  const record = {query_id:q.id, query:q.query, intent:q.intent, system, run,
    checked_at:new Date().toISOString(), requested_url:url,
    model_version:'не указана', language:'ru', region:'параметр RU; фактический регион — на скриншоте',
    search_mode:system === 'google' ? 'AI Mode (udm=50)' : 'Search: Answer with AI',
    status:'needs_review'};
  try {
    const response = await page.goto(url, {waitUntil:'domcontentloaded', timeout:45000});
    record.http_status = response?.status();
    if (system === 'google') {
      // Only dismiss the ordinary optional-cookie consent dialog.
      const rejected = await page.evaluate(() => {
        const b = [...document.querySelectorAll('button')].find(e => /^(Отклонить все|Reject all)$/.test(e.innerText.trim()));
        if (!b) return false;
        b.click(); return true;
      });
      if (rejected) { await pause(2000); await page.goto(url, {waitUntil:'domcontentloaded', timeout:45000}); }
    }
    // Bounded wait for streamed answer; no re-submission of the query.
    await pause(9000);
    const extracted = await page.evaluate(system => {
      const visible = e => !!(e.getClientRects().length);
      const body = document.body.innerText;
      const answer = system === 'brave'
        ? document.querySelector('.chatllm-answer')
        : document.querySelector('[data-container-id="main-col"]') || document.querySelector('section.bzXtMb');
      const links = root => [...root.querySelectorAll('a[href]')].filter(visible)
        .map(a => ({text:a.innerText, url:a.href})).filter(a => /^https?:/.test(a.url));
      return {page_text:body, answer_text:answer?.innerText || '',
        answer_selector:answer ? (system === 'brave' ? '.chatllm-answer' : answer.tagName + '.' + answer.className) : null,
        answer_links:answer ? links(answer) : [], page_links:links(document.body),
        title:document.title, final_url:location.href};
    }, system);
    Object.assign(record, extracted);
    if (/Подтвердите, что запросы|проверки безопасности|verify you are human|unusual traffic|подозрительный трафик|Проверяем, что вы не робот|Перетащите ползунок/i.test(record.page_text)) {
      record.status = 'unavailable'; record.reason = 'human_verification_required';
    } else if (!record.answer_text.trim()) {
      record.reason = 'no_confirmed_ai_answer_container';
    }
    await page.screenshot({path:path.join(base, 'evidence', stem + '.png'), fullPage:true});
    record.screenshot = `evidence/${stem}.png`;
    fs.writeFileSync(path.join(base, 'results', stem + '.txt'), record.page_text, 'utf8');
  } catch (e) {
    record.status = 'error'; record.reason = e.message;
  } finally {
    fs.writeFileSync(output, JSON.stringify(record, null, 2));
    console.log(stem, record.status, record.reason || '', record.answer_text?.length || 0);
    await context.close();
  }
  return record;
}

(async () => {
  fs.mkdirSync(path.join(base, 'evidence'), {recursive:true});
  fs.mkdirSync(path.join(base, 'results'), {recursive:true});
  const args = ['--lang=ru-RU'];
  if (process.env.BROWSER_HOST_RULES) args.push('--host-resolver-rules=' + process.env.BROWSER_HOST_RULES);
  const browser = await puppeteer.launch({executablePath:process.env.CHROMIUM_PATH || '/usr/bin/chromium', headless:true, args});
  try {
    const blocked = new Set();
    for (const {q, run} of jobs) for (const system of systems) {
      if (blocked.has(system)) continue;
      const record = await collect(browser, system, q, run);
      if (record?.reason === 'human_verification_required') blocked.add(system);
      await pause(2500);
    }
  } finally { await browser.close(); }
})().catch(e => {console.error(e); process.exitCode = 1;});
