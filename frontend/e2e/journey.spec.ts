// The demo journey: worker list -> reasons -> done -> offline measurement -> sync -> supervisor escalation.
// Also captures the screenshots used in the documentation.
import { expect, test, type Page } from "@playwright/test";
import { join } from "node:path";

const SHOTS = join(import.meta.dirname, "..", "..", "docs", "screenshots");
const shot = (page: Page, name: string, fullPage = false) => page.screenshot({ path: join(SHOTS, `${name}.png`), fullPage });

async function login(page: Page, user: string) {
  await page.goto("/login");
  await page.evaluate(() => localStorage.removeItem("ps.session"));
  await page.goto("/login");
  const card = page.getByTestId(`user-${user}`);
  await card.click();
  await page.getByTestId("pin").fill("1234");
  if (!(await page.getByTestId("consent").isChecked())) await page.getByTestId("consent").check();
  await page.getByTestId("login-go").click();
}

test.beforeAll(async ({ request }) => {
  const r = await request.post("http://127.0.0.1:8000/api/v1/auth/demo-login", { data: { user_id: "admin", pin: "1234" } });
  const { access_token } = (await r.json()) as { access_token: string };
  const reset = await request.post("http://127.0.0.1:8000/api/v1/admin/demo-reset", { headers: { Authorization: `Bearer ${access_token}` } });
  expect(reset.ok()).toBeTruthy();
});

test("worker journey, offline sync and supervisor escalation", async ({ page, context }) => {
  await login(page, "aww-07");
  await expect(page).toHaveURL(/today/);
  await expect(page.getByTestId("list-date")).toHaveText("8 Dec 2026");
  const rows = page.locator("[data-testid^=today-]");
  await expect(rows.nth(0)).toContainText("प्रिया");
  await expect(rows.nth(1)).toContainText("आरव");
  await shot(page, "01-today");

  await rows.nth(1).click();
  await page.getByTestId("why").click();
  await expect(page.getByText("3 माह से वज़न 8.0 किलो पर रुका").first()).toBeVisible();
  await shot(page, "02-child-why", true);
  await page.getByTestId("task-done").click();
  await expect(page.getByTestId("task").getByRole("status")).toBeVisible();

  // make sure the app shell and Kabir's record are cached, then cut the network
  await page.goto("/today");
  await page.reload();
  await page.waitForFunction(() => !!navigator.serviceWorker.controller);
  await page.goto("/child/PS-07-0005/measure");
  await expect(page.getByTestId("utterance")).toBeVisible();
  await context.setOffline(true);

  await page.getByTestId("utterance").fill("कबीर का वज़न सात किलो दो सौ ग्राम");
  await page.getByTestId("utterance").press("Enter");
  await page.getByTestId("readback-yes").click();
  await expect(page.getByTestId("dq")).toContainText("दोबारा तौलें");
  await shot(page, "03-offline-reweigh");
  await page.getByTestId("reweigh").click();
  for (const k of ["8", ".", "5"]) await page.getByRole("button", { name: k, exact: true }).click();
  await page.getByTestId("save").click();
  await expect(page.getByTestId("measure-result")).toContainText("फ़ोन में सहेजा");
  await expect(page.getByTestId("sync-status")).toContainText("भेजने बाकी");

  await context.setOffline(false);
  await expect(page.getByTestId("sync-status")).not.toContainText("भेजने बाकी", { timeout: 30_000 });
  await expect(page.getByTestId("sync-status")).toContainText("ऑनलाइन");

  await page.setViewportSize({ width: 1280, height: 860 });
  await login(page, "sup-sec4");
  await expect(page).toHaveURL(/sector/);
  await expect(page.getByTestId("centre-AWC-15")).toContainText("52");
  await shot(page, "04-supervisor");
  await page.goto("/sector/escalations");
  await expect(page.locator("[data-testid^=esc-]").filter({ hasText: "AWC-15" }).first()).toBeVisible();

  await login(page, "cdpo");
  await expect(page.getByTestId("report-card")).toBeVisible();
  await shot(page, "05-block");
  for (const [path, name] of [["/evidence", "06-evidence"], ["/impact", "07-impact"], ["/responsible-ai", "08-responsible-ai"], ["/architecture", "09-architecture"]] as const) {
    await page.goto(path);
    await expect(page.locator("main h1")).toBeVisible();
    await page.waitForLoadState("networkidle");
    await shot(page, name);
  }

  await login(page, "admin");
  await expect(page).toHaveURL(/block/);
  await page.goto("/responsible-ai");
  await page.getByTestId("demo-reset").click();
  await expect(page.getByTestId("demo-reset")).toContainText("✓", { timeout: 60_000 });
});
