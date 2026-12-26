import { chromium } from "../frontend/node_modules/playwright-core/index.mjs";
import { randomUUID } from "node:crypto";
import assert from "node:assert/strict";
const browser = await chromium.launch({ channel: "chrome", headless: true });
try {
  const errors = [];
  const open = async () => {
    const page = await browser.newPage({
      viewport: { width: 1440, height: 940 },
    });
    page.setDefaultTimeout(16000);
    page.on("pageerror", (err) => errors.push(err.message));
    page.on("response", (r) => {
      if (r.status() >= 400) console.log(new URL(r.url()).pathname, r.status());
    });
    await page.route("http://localhost:8080/**", (r) =>
      r.continue({
        url: r.request().url().replace("localhost:8080", "127.0.0.1:18180"),
      }),
    );
    await page.route("http://localhost:8090/**", (r) =>
      r.continue({
        url: r.request().url().replace("localhost:8090", "127.0.0.1:18190"),
      }),
    );
    return page;
  };
  const p = await open();
  const origin = "http://127.0.0.1:4200/";
  const go = async (s) => p.goto(origin + s);
  const field = (n) => p.locator("[formcontrolname=" + n + "]");
  const click = async (s) =>
    p.getByRole("button", { name: s, exact: true }).click();
  const password = randomUUID(),
    email = randomUUID() + "@example.org";
  await go("");
  await p.locator("restaurant-card").first().waitFor();
  await p.screenshot({ path: "docs/home.png" });
  await go("register");
  await field("name").fill("Demo");
  await field("city").selectOption("Bengaluru");
  await field("email").fill(email);
  await field("password").fill(password);
  await field("confirm").fill(password);
  await click("Register");
  await p.getByText(/Registration complete/).waitFor();
  await go("login");
  await field("email").fill(email);
  await field("password").fill(password);
  await click("Log in");
  await p.waitForURL("**/home");
  await go("profile");
  await p.getByRole("button", { name: "Save changes" }).waitFor();
  await p.waitForFunction(
    () => document.querySelector("[formcontrolname=name]")?.value === "Demo",
  );
  for (const [k, v] of Object.entries({
    address: "Demo delivery point",
    latitude: "12.94113",
    longitude: "77.65974",
    allergies: "Peanuts",
    budget: "300",
  }))
    await field(k).fill(v);
  await click("Save changes");
  await p.getByText("Preferences saved.").waitFor();
  console.log("Registration, login and profile passed");
  await go("restaurants");
  await field("q").fill("Schezwan");
  await click("Search");
  await p.locator("restaurant-card").first().waitFor();
  await go("menu/R019");
  await p.getByText("Schezwan Fried Rice", { exact: false }).first().waitFor();
  console.log("Search and menu passed");
  await go("genie");
  const input = p.getByLabel("Message Genie");
  await input.waitFor();
  await p.evaluate(() => {
    window.SpeechRecognition = class {
      start() {
        this.onresult({
          results: [[{ transcript: "Review before ordering" }]],
        });
        this.onend();
      }
    };
  });
  await click("Microphone");
  assert.equal(await input.inputValue(), "Review before ordering");
  assert.equal(await p.locator(".message").count(), 0);
  console.log("Voice review passed (mock recognition only)");
  const send = async (text) => {
    await input.fill(text);
    const waiting = p.waitForResponse((r) => r.url().endsWith("/chat/stream"));
    await click("Send ↑");
    const resp = await waiting;
    assert(resp.ok());
    const events = (await resp.text()).trim().split("\n").map(JSON.parse);
    assert.equal(events.at(-1).type, "done");
    assert(!events.some((e) => e.type === "error"));
    return events;
  };
  const events = await send(
    "Order something spicy under ₹300 that arrives in 30 minutes, no peanuts, I am vegetarian",
  );
  const quote = events.find((e) => e.type === "preview")?.preview;
  assert(quote && quote.total < 300 && quote.eta <= 30);
  const d = events.filter((e) => e.type === "cart").at(-1).cart.items[0].dish;
  assert(d.veg && !d.allergens.includes("peanut") && d.spiceLevel >= 4);
  console.log("Demo:", d.id, d.name, quote.total, quote.eta);
  await p
    .locator("#basket")
    .getByText(/Yes, place my order/)
    .waitFor();
  await p.screenshot({ path: "docs/preview.png" });
  await p
    .locator("#basket")
    .getByText(/Yes, place my order/)
    .click();
  await p.getByText("Delivery update · ACCEPTED", { exact: true }).waitFor();
  console.log("Authenticated SSE accepted");
  await send("Cancel my order");
  const cancel = await send("Confirm cancellation");
  assert(
    cancel.some((e) => e.type === "order_status" && e.status === "CANCELLED"),
  );
  await go("group");
  await click("Create group");
  const invite = await p.locator("input[readonly]").inputValue();
  const guest = await open();
  await guest.goto(origin);
  await guest.evaluate(async () => {
    const r = await fetch("http://localhost:8080/api/eval/token", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        diet: "veg",
        allergens: [],
        city: "Bengaluru",
        budget: 500,
      }),
    });
    sessionStorage.setItem("jwt", (await r.json()).token);
  });
  await guest.goto(invite);
  await guest.getByText("Shared cart").waitFor();
  await guest.getByLabel("Restaurant").selectOption("R019");
  const row = guest
    .locator(".line")
    .filter({ hasText: "Schezwan Fried Rice" })
    .filter({ hasText: "228" })
    .first();
  await row.getByRole("button", { name: "Add" }).click();
  await guest
    .getByText(/You ·|You/)
    .first()
    .waitFor();
  await click("Refresh contributions");
  await p.getByText("Guest 1", { exact: true }).waitFor();
  assert.deepEqual(errors, []);
  console.log("Group invitation and contribution passed");
} finally {
  await browser.close();
}
