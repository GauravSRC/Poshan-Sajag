// Integrity review, audit-chain check and a failure switch, then accessibility on the key screens.
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

async function login(page: Page, user: string) {
  await page.goto("/login");
  await page.evaluate(() => localStorage.removeItem("ps.session"));
  await page.goto("/login");
  const card = page.getByTestId(`user-${user}`);
  if (!(await card.isVisible().catch(() => false))) await page.getByRole("button", { name: /^\+ / }).click();
  await card.click();
  await page.getByTestId("pin").fill("1234");
  if (!(await page.getByTestId("consent").isChecked())) await page.getByTestId("consent").check();
  await page.getByTestId("login-go").click();
  await page.waitForURL((u) => !u.pathname.startsWith("/login"));
}

test("officer sees the ration mismatch; admin verifies the log and switches a service off", async ({ page }) => {
  await login(page, "cdpo");
  await page.goto("/sector/integrity");
  const flag = page.getByTestId("flag-AWC-12:RATION");
  await expect(flag).toBeVisible();
  await flag.locator("summary").click();
  await expect(flag.locator("table")).toContainText("2026-11");
  await page.getByTestId("visit-AWC-12:RATION").click();
  await expect(flag).toContainText("cdpo");

  await login(page, "admin");
  await page.goto("/responsible-ai");
  await page.getByTestId("verify-chain").click();
  await expect(page.getByTestId("chain-result")).toContainText("Chain intact");
  const llm = page.getByTestId("chaos-llm_down");
  await llm.check();
  await expect(llm).toBeChecked();
  await llm.uncheck();
  await expect(llm).not.toBeChecked();
});

async function seriousViolations(page: Page, path: string): Promise<string[]> {
  await page.goto(path);
  await page.waitForLoadState("networkidle");
  const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  return violations.filter((v) => v.impact === "serious" || v.impact === "critical")
    .map((v) => `${path}: ${v.id} (${v.nodes.length}) ${v.nodes[0]?.target.join(" ") ?? ""}`);
}

test("no serious or critical accessibility violations on ten key routes", async ({ page }) => {
  const found: string[] = [];
  found.push(...(await seriousViolations(page, "/login")));
  await login(page, "aww-07");
  for (const p of ["/today", "/child/PS-07-0002", "/child/PS-07-0002/measure", "/followups", "/settings"]) {
    found.push(...(await seriousViolations(page, p)));
  }
  await login(page, "cdpo");
  for (const p of ["/block", "/sector/integrity", "/evidence", "/responsible-ai"]) {
    found.push(...(await seriousViolations(page, p)));
  }
  expect(found).toEqual([]);
});
