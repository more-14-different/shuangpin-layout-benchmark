import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { readFileSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { createHash } from 'node:crypto';

const require = createRequire(import.meta.url);
const { chromium } = require(
  process.env.PLAYWRIGHT_MODULE ||
    'D:/C2D/Documents/rime-snow-pinyin/scripts/node_modules/playwright-core',
);

const work = resolve(process.env.R11_WORK || 'research/.cache/final-m2-d2-cgx-r11');
const html = resolve(process.env.R11_HTML || work + '/candidate.html');
const pub = JSON.parse(readFileSync(work + '/publication.json', 'utf8'));
const spec = JSON.parse(readFileSync('research/config/untoned-2126-final-m2-d2-cgx.json', 'utf8'));
const id = spec.id;

const browser = await chromium.launch({
  executablePath:
    process.env.EDGE_PATH ||
    'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  headless: true,
  args: ['--js-flags=--max-old-space-size=2048'],
});
const page = await browser.newPage({ viewport: { width: 1700, height: 1300 } });
const errors = [];
page.on('pageerror', (e) => errors.push(String(e)));

try {
  await page.goto(pathToFileURL(html).href, { timeout: 180000 });
  await page.waitForFunction(() => window.App7?.ready, null, { timeout: 180000 });

  // 1. Check benchmark table row (v5.2 + v6.1 v7)
  await page.locator('#tabs [data-action="nav:benchmark"]').click();
  await page.locator('#uxQuery').evaluate((n, q) => {
    n.value = q;
    n.dispatchEvent(new Event('input', { bubbles: true }));
  }, id);
  const benchTable = page.locator('table[data-ux-table="benchmark"]');
  await benchTable.waitFor();
  const benchRow = benchTable.locator(`tr[data-dv-scheme="${id}"]`);
  assert.equal(await benchRow.count(), 1, 'benchmark row missing');
  const v52Text = await benchRow.locator(`[data-ckt-v52-id="${id}"]`).textContent();
  const v61Text = await benchRow.locator(`[data-ckt-v61-id="${id}"]`).textContent();
  assert.equal(v52Text, pub.metrics.cktV52.toFixed(9));
  assert.equal(v61Text, spec.ckt61.score.toFixed(9));

  // 2. Check fair table row
  await page.locator('[data-action="fair"]').click();
  const fairV52 = page.locator(`table[data-ux-table="fair"] [data-ckt-v52-id="${id}"]`);
  const fairV61 = page.locator(`table[data-ux-table="fair"] [data-ckt-v61-id="${id}"]`);
  assert.equal(await fairV52.count(), 1, 'fair v5.2 cell missing');
  assert.equal(await fairV61.count(), 1, 'fair v6.1 cell missing');

  // 3. Check scheme detail view + CKT 6.1 v7 card + SVG keymap
  await page.locator('#tabs [data-action="nav:scheme"]').click();
  await page.locator('#nf6SchemeQuery').fill(id);
  await page.locator('#nf6SchemeList').selectOption(id);
  await page.waitForFunction((target) => window.App7.current().id === target, id);

  assert.equal(await page.locator('#cktV52Detail').getAttribute('data-scheme'), id);
  const v61Panel = page.locator('#finalM2D2CgxV61');
  assert.equal(await v61Panel.count(), 1, 'CKT 6.1 v7 detail card missing');
  assert.equal(await v61Panel.getAttribute('data-ckt61-v7'), id);
  const panelText = await v61Panel.textContent();
  assert.ok(panelText.includes('12/12/24'), 'missing keytao policy in panel');
  assert.ok(panelText.includes('21/12/21'), 'missing sanpin policy in panel');
  for (const f of [1, 2, 3, 5]) {
    assert.ok(panelText.includes(spec.ckt61.scenarios[f].toFixed(9)), `missing ${f}x score in panel`);
  }

  const svgCount = await page.locator('#svgbox svg').count();
  assert.ok(svgCount >= 1, 'keymap SVG missing');
  await page.locator('#svgbox').screenshot({ path: work + '/keymap.png' });

  // 4. Verify CSV export contains FINAL_M2_D2_CGX
  await page.locator('#tabs [data-action="nav:benchmark"]').click();
  await page.locator('#uxQuery').evaluate((n, q) => {
    n.value = q;
    n.dispatchEvent(new Event('input', { bubbles: true }));
  }, id);
  const [download] = await Promise.all([
    page.waitForEvent('download'),
    page.locator('[data-action="export-visible"]').click(),
  ]);
  const csv = readFileSync(await download.path(), 'utf8');
  assert.ok(csv.includes(id), 'CSV export missing id');
  assert.match(csv, /CKT v5\.2/);
  assert.match(csv, /CKT 6\.1/);

  // 5. Verify existing toned candidate T2126-QAZ7-M15-RP34-ER still intact
  const erCheck = await page.evaluate(() => ({
    erV61: D.cktV61.schemes['T2126-QAZ7-M15-RP34-ER']?.score,
    rc26V52: D.cktV52.schemes['RC26-39a5bfdc045342cd']?.v52?.score,
    catalogue: D.entries.length,
    v61Count: Object.keys(D.cktV61.schemes).length,
  }));
  assert.equal(erCheck.catalogue, pub.catalogueAfter);
  assert.ok(Number.isFinite(erCheck.erV61));
  assert.ok(Number.isFinite(erCheck.rc26V52));

  assert.deepEqual(errors, []);
  const output = {
    id,
    v52Text,
    v61Text,
    svgCount,
    erCheck,
    errors,
    htmlSha256: createHash('sha256').update(readFileSync(html)).digest('hex'),
  };
  writeFileSync(work + '/browser.json', JSON.stringify(output, null, 2) + '\n');
  console.log(JSON.stringify(output));
} finally {
  await browser.close();
}
