import { chromium } from 'playwright-core';
import assert from 'node:assert/strict';

// Exercise the UI with a simulated returning account, without writing any records.
const browser = await chromium.launch({ channel: 'chrome' });
try {
  const page = await browser.newPage();
  page.setDefaultTimeout(8000);
  const profile = {
    name: 'Demo',
    city: 'Bengaluru',
    allergies: [],
    cuisines: [],
    diet: 'Vegetarian',
    budget: 500,
  };
  const dish = {
    id: 'D0001',
    name: 'Test dosa',
    price: 100,
    available: true,
    restaurant: { id: 'R001', name: 'Demo', open: true },
    warnings: [],
    allergens: [],
  };
  let plans = 0;
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await page.route('**/api/**', (route) => {
    const url = new URL(route.request().url());
    if (url.searchParams.get('view') === 'plan') plans++;
    const json = url.pathname.endsWith('/login')
      ? { token: 'same-account' }
      : url.pathname.endsWith('/profile')
        ? profile
        : url.pathname.endsWith('/cities')
          ? ['Bengaluru']
          : url.pathname.endsWith('/cart')
            ? { items: [] }
            : { restaurants: [], dishes: [dish], previous: [dish] };
    return route.fulfill({ json });
  });
  const login = async () => {
    await page.locator('[formcontrolname=email]').fill('test@example.org');
    await page.locator('[formcontrolname=password]').fill('example-only');
    await page.getByRole('button', { name: 'Log in', exact: true }).click();
    await page.waitForURL('**/home');
  };
  async function fresh() {
    await page.getByRole('heading', { name: 'Popular restaurants' }).waitFor();
    await page.locator('.skeleton').first().waitFor({ state: 'hidden' });
    assert.equal(await page.getByRole('searchbox').inputValue(), '');
    assert.equal(await page.locator('dish-card').count(), 0);
    assert.equal(
      await page
        .getByText(
          /generate (new )?diet plan|edit preferences|your diet plan|from your past orders/i,
        )
        .count(),
      0,
    );
    assert.equal(plans, 0);
  }
  await page.goto('http://127.0.0.1:4200/login?next=%2Fhome%3Fq%3Ddosa');
  await login();
  await fresh();
  await page.reload();
  await fresh();
  await page.getByRole('searchbox').fill('dosa');
  await page.getByRole('button', { name: 'Search', exact: true }).click();
  await page.locator('dish-card').first().waitFor();
  await page.getByRole('link', { name: 'Settings', exact: true }).click();
  await page.getByRole('button', { name: 'Log out' }).click();
  await login();
  await fresh();
  assert.deepEqual(errors, []);
  console.log('Passed: fresh dashboard, refresh, search, logout and same-account login');
} finally {
  await browser.close();
}
