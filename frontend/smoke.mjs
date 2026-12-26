import { chromium } from 'playwright-core';
import assert from 'node:assert/strict';
const browser = await chromium.launch({ channel: 'chrome', headless: true });
try {
  const page = await browser.newPage();
  page.setDefaultTimeout(6000);
  const errors = [];
  page.on('pageerror', (e) => {
    errors.push(e.message);
    console.error(e.message);
  });
  let placed = 0;
  const dish = {
    id: 'a',
    name: 'Pizza',
    price: 2100,
    restaurant: { name: 'Test', open: true },
    allergens: [],
    warnings: [],
  };
  const cart = {
    version: 'v',
    items: [{ dish, quantity: 1 }],
    total: 2100,
    errors: [],
    budget: 500,
  };
  await page.route('**/api/**', async (r) => {
    const path = new URL(r.request().url()).pathname.slice(4);
    const data = {
      '/auth/login': { token: 'test' },
      '/profile': { name: 'Sam', allergies: [], cuisines: [] },
      '/restaurants': { restaurants: [], dishes: [], previous: [] },
      '/cart': cart,
      '/cart/items': cart,
      '/chat': [],
      '/orders/preview': {
        ...cart,
        confirmationId: 'server',
        expiresAt: new Date(Date.now() + 60000).toISOString(),
        text: 'Server preview',
      },
      '/orders/confirm': { id: '123' },
      '/orders/123': { id: '123', status: 'PLACED' },
    }[path];
    if (path === '/orders/confirm') {
      assert.equal(r.request().postDataJSON().approved, true);
      if (!r.request().postDataJSON().extraConfirmed)
        return r.fulfill({ json: { requiresExtraConfirmation: true } });
      placed++;
      assert.equal(r.request().postDataJSON().extraConfirmed, true);
    }
    if (path === '/chat/stream')
      return r.fulfill({
        body: '{"type":"delta","text":"Hello Sam"}\n{"type":"preview_requested"}\n',
      });
    await r.fulfill({ json: data || [] });
  });
  const go = (path) => page.goto('http://127.0.0.1:4200/' + path);
  const click = (name) => page.getByRole('button', { name, exact: true }).click();
  await go('');
  await page.locator('.hero').waitFor();
  for (const width of [1280, 375]) {
    await page.setViewportSize({ width, height: 870 });
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  }
  await go('genie');
  await page.locator('[type=email]').fill('test@example.org');
  await page.locator('[type=password]').fill('example123');
  await click('Log in');
  await click('Show my total');
  await page.getByText('Hello Sam').waitFor();
  await go('cart');
  await page.getByText('Preview order', { exact: true }).click();
  await page.getByText('Server preview').waitFor();
  await click('Confirm order');
  assert.equal(placed, 0);
  await click('Confirm again · ₹2100');
  await page.waitForURL('**/track/123');
  assert.equal(placed, 1);
  assert.deepEqual(errors, []);
  console.log('Browser smoke checks passed');
} finally {
  await browser.close();
}
