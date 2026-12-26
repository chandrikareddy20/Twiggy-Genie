import { chromium } from "../frontend/node_modules/playwright-core/index.mjs";
const browser = await chromium.launch({ channel: "chrome", headless: true });
try {
  const page = await browser.newPage();
  page.setDefaultTimeout(9000);
  page.on("response", (r) => {
    if (r.status() >= 400) console.log(r.status(), new URL(r.url()).pathname);
  });
  await page.goto("http://127.0.0.1:4200/");
  await page.evaluate(async () => {
    const response = await fetch("http://localhost:8080/api/eval/token", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({
        diet: "veg",
        allergens: ["peanuts"],
        city: "Bengaluru",
        budget: 3000,
      }),
    });
    if (!response.ok) throw Error("Cannot create evaluator");
    const { token } = await response.json();
    sessionStorage.setItem("jwt", token);
    const add = await fetch("http://localhost:8080/api/cart/add", {
      method: "POST",
      headers: {
        "content-type": "application/json",
        Authorization: "Bearer " + token,
      },
      body: JSON.stringify({ dishId: "D0001", quantity: 6 }),
    });
    if (!add.ok) throw Error("Cannot add to cart");
  });
  await page.goto("http://127.0.0.1:4200/cart");
  await page.getByText("Preview order", { exact: true }).click();
  await page
    .getByRole("button", { name: "Confirm order", exact: true })
    .click();
  await page.getByRole("button", { name: /Confirm again/ }).click();
  await page.waitForURL("**/track/*");
  await page.getByRole("button", { name: "Cancel order" }).click();
  await page.getByText("Cancelled", { exact: true }).waitFor();
  console.log("Real browser/API checkout and cancellation passed");
} finally {
  await browser.close();
}
