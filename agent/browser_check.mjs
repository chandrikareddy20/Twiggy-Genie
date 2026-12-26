// Run only on the local simulated Commerce environment. Creates a new evaluator and order.
import { chromium } from "../frontend/node_modules/playwright-core/index.mjs";
import assert from "node:assert/strict";
const browser = await chromium.launch({ channel: "chrome", headless: true });
try {
  const page = await browser.newPage();
  const errors = [];
  page.setDefaultTimeout(20000);
  page.on("pageerror", (err) => {
    errors.push(err.message);
    console.log(err.message);
  });
  page.on("requestfailed", (r) =>
    console.log(new URL(r.url()).pathname, r.failure().errorText),
  );
  page.on("console", (m) => {
    if (m.type() === "error") console.log(m.text().slice(0, 140));
  });
  page.on("response", (res) => {
    if (res.status() >= 400)
      console.log(res.status(), new URL(res.url()).pathname);
  });
  await page.goto("http://127.0.0.1:4200/");
  await page.evaluate(async () => {
    const response = await fetch("http://localhost:8080/api/eval/token", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        diet: "veg",
        allergens: ["peanuts"],
        budget: 5000,
        city: "Bengaluru",
      }),
    });
    if (!response.ok) throw Error("Evaluator unavailable");
    sessionStorage.setItem("jwt", (await response.json()).token);
  });
  await page.goto("http://127.0.0.1:4200/genie");
  const send = async (text) => {
    await page.getByLabel("Message Genie").fill(text);
    const req = page.waitForResponse((r) => r.url().endsWith("/chat/stream"), {
      timeout: 12000,
    });
    await page.locator(".composer button:not([type=button])").click();
    const response = await req;
    assert(response.ok());
    const events = (await response.text()).trim().split("\n").map(JSON.parse);
    console.log(
      text,
      events
        .filter((e) => e.type === "tool_complete")
        .map((e) => e.name + " " + e.code)
        .join(", "),
    );
    assert(!events.some((e) => e.type === "error"));
    assert(!JSON.stringify(events).includes("confirmationId"));
    assert.equal(events.at(-1).type, "done");
    return events;
  };
  await send("Find dosa");
  await send("Add it");
  const edit = await send("Make it two");
  assert.equal(
    edit.filter((e) => e.type === "cart").at(-1).cart.items[0].quantity,
    2,
  );
  const preview = await send("Preview order");
  assert(preview.some((e) => e.type === "confirmation_required"));
  assert(!preview.some((e) => e.name === "place_order"));
  const approved = await send("Yes, place my order");
  assert(
    approved.some((e) => e.type === "order_status" && e.status === "PLACED"),
  );
  await send("Where is my food?");
  await send("Cancel my order");
  const cancelled = await send("Confirm cancellation");
  assert(
    cancelled.some(
      (e) => e.type === "order_status" && e.status === "CANCELLED",
    ),
  );
  assert.deepEqual(errors, []);
  console.log("PASS: Angular → chat → HTTPS MCP → Commerce → MongoDB");
} finally {
  await browser.close();
}
