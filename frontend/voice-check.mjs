import { chromium } from 'playwright-core';
import assert from 'node:assert/strict';

const browser = await chromium.launch({
  channel: 'chrome',
  args: ['--use-fake-device-for-media-stream'],
});
try {
  const page = await browser.newPage({ permissions: ['microphone'] });
  const errors = [];
  page.on('pageerror', (err) => errors.push(err.message));
  page.setDefaultTimeout(8000);
  await page.route('**/api/**', (route) =>
    route.fulfill({
      json: route.request().url().endsWith('/profile')
        ? { name: 'Test', allergies: [] }
        : route.request().url().endsWith('/cart')
          ? { items: [], total: 0 }
          : [],
    }),
  );
  await page.addInitScript(() => {
    sessionStorage.setItem('jwt', 'voice-test');
    window.SpeechRecognition = class {
      start() {
        window.recognizer = this;
        setTimeout(() => this.onstart(), 10);
      }
      stop() {
        this.onend();
      }
      abort() {
        this.onend();
      }
    };
  });
  await page.goto('http://127.0.0.1:4200/genie');
  const mic = page.getByRole('button', { name: 'Microphone', exact: true });
  const input = page.getByLabel('Message Genie');
  await input.fill('Find');
  await mic.click();
  await page.getByText('Listening… Speak now.').waitFor();
  await page.evaluate(() => {
    window.recognizer.onresult({ results: [[{ transcript: 'two' }]] });
    window.recognizer.onresult({ results: [[{ transcript: 'two dosas' }]] });
  });
  await page.getByLabel('Stop microphone').click();
  assert.equal(await input.inputValue(), 'Find two dosas');
  await mic.click();
  await page.getByText('Listening… Speak now.').waitFor();
  await page.evaluate(() => {
    window.recognizer.onerror({ error: 'network' });
    window.recognizer.onend();
  });
  await page.getByText(/could not reach its speech service/).waitFor();
  await page.evaluate(() => {
    navigator.mediaDevices.getUserMedia = async () => {
      throw new DOMException('denied', 'NotAllowedError');
    };
  });
  await mic.click();
  await page.getByText(/Microphone blocked/).waitFor();
  assert.equal(await input.inputValue(), 'Find two dosas');
  assert.equal(await input.isEditable(), true);
  assert.deepEqual(errors, []);
  console.log(
    'Passed: virtual mic, transcript, stop, retry, network failure, blocked permission, draft recovery',
  );
} finally {
  await browser.close();
}
