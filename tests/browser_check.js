// Clicks that the Python interface tests cannot make. Needs Node and Playwright.
// Start the interface first: streamlit run app.py --server.port 8599
const { chromium } = require('playwright');
const assert = require('assert');
const fs = require('fs');

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1440, height: 1100 }, acceptDownloads: true });
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  const has = async text => page.getByText(text, { exact: false }).first().waitFor({ timeout: 10000 });
  const ok = name => console.log('PASS', name);

  await page.goto('http://localhost:8599/');
  await has('Warehouse tablets'); ok('opens on PR-015');

  const table = await page.locator('[data-testid=stDataFrame] canvas').first().boundingBox();
  await page.mouse.click(table.x + 17, table.y + 35 * 6 + 17);
  await page.waitForURL(/request=PR-006/);
  await page.getByRole('heading', { name: 'Conveyor bearing, line stopped' }).waitFor();
  // Both versions of the page exist for a moment while Streamlit redraws.
  await page.waitForFunction(() => document.querySelectorAll('[role=tablist]').length === 1); ok('selecting a row opens it');

  for (const tab of ['Timeline', 'All readings', 'Rules not used', 'Full record']) {
    await page.getByRole('tab', { name: tab }).click();
    await page.getByRole('tabpanel').filter({ visible: true }).first().waitFor();
  }
  ok('every tab opens');

  const [download] = await Promise.all([page.waitForEvent('download'),
    page.getByRole('button', { name: 'Download record' }).click()]);
  const record = JSON.parse(fs.readFileSync(await download.path(), 'utf8'));
  assert.strictEqual(record.decision.request_id, 'PR-006');
  assert.ok(Object.keys(record.input_hashes).length); ok('record downloads with input hashes');

  await page.getByText('Disputed 6').click();
  await has('Window cleaning contract'); ok('status filter');

  for (const [name, text] of [['Comparisons', 'Outcome changed'], ['Try a request', 'Your request'],
                              ['Documents', 'Approval limits'], ['Requests', 'Purchase requests']]) {
    await page.getByRole('link', { name }).click(); await has(text);
  }
  ok('navigation between all pages');
  assert.deepStrictEqual(errors, []); ok('no page errors');
  await browser.close();
})().catch(e => { console.error('FAIL', e.message); process.exit(1); });
