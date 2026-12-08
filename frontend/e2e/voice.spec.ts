// Aarav by voice, against the mock speech provider and the browser's fake microphone: ask a question, hear the
// answer, then dictate a weight. Nothing is saved without a tick.
import { expect, test, type Page } from "@playwright/test";

test.use({ serviceWorkers: "block" }); // so that request routing below sees every call

/** The mock provider returns whatever this header says (percent-encoded UTF-8). */
async function say(page: Page, transcript: string) {
  await page.unroute("**/api/v1/voice/asr**");
  await page.route("**/api/v1/voice/asr**", (route) =>
    route.continue({ headers: { ...route.request().headers(), "x-mock-transcript": encodeURIComponent(transcript) } }));
}

async function record(page: Page, button: string) {
  await page.getByTestId(button).click();
  await expect(page.getByTestId("voice-timer")).toBeVisible();
  await page.waitForTimeout(700);
  await page.getByTestId("voice-stop").click();
}

test("Aarav: ask by voice, listen, then dictate a weight", async ({ page }) => {
  await page.goto("/login");
  await page.getByTestId("user-aww-07").click();
  await page.getByTestId("pin").fill("1234");
  await page.getByTestId("consent").check();
  await page.getByTestId("login-go").click();
  await page.locator("[data-testid^=today-]").filter({ hasText: "आरव" }).click();
  await expect(page).toHaveURL(/child\//);
  const childPath = new URL(page.url()).pathname;

  // ---- question by voice: timer and stop, editable transcript, answer, spoken reply
  await expect(page.getByTestId("ask-voice")).toBeVisible();
  await say(page, "आरव का वज़न क्यों रुका है");
  await record(page, "ask-voice");
  const box = page.getByTestId("question");
  await expect(box).toHaveValue("आरव का वज़न क्यों रुका है");
  await box.fill("आरव का वज़न क्यों नहीं बढ़ रहा है");
  const tts = page.waitForResponse((r) => r.url().includes("/api/v1/voice/tts"));
  await page.getByTestId("ask-send").click();
  await expect(page.getByTestId("answer")).toContainText("आरव का वज़न क्यों नहीं बढ़ रहा है");
  await expect(page.getByTestId("answer").locator("p[lang=hi]").first()).toContainText(/[ऀ-ॿ]/);
  expect((await tts).ok()).toBeTruthy();
  await expect(page.getByTestId("answer-audio")).toHaveAttribute("data-state", "idle");
  await page.getByTestId("audio-replay").click();

  // ---- weight by voice: confirmation card with child, value, unit and date; ✗ discards, ✓ only fills
  let saves = 0;
  page.on("request", (r) => { if (r.method() === "POST" && r.url().includes("/measurements")) saves += 1; });
  await page.goto(`${childPath}/measure`);
  await say(page, "आरव का वज़न आठ किलो एक सौ ग्राम");
  await record(page, "speak");
  const card = page.getByTestId("confirm-card");
  await expect(card).toContainText("आरव");
  await expect(card).toContainText("8.1 किलो");
  await expect(card).toContainText("08/12/2026");
  await page.getByTestId("readback-no").click();
  await expect(card).toBeHidden();
  await expect(page.getByTestId("value-weight")).toHaveText("—");
  await record(page, "speak");
  await page.getByTestId("readback-yes").click();
  await expect(page.getByTestId("value-weight")).toHaveText("8.1");
  expect(saves).toBe(0);

  // ---- another child's name is refused here
  await say(page, "कबीर का वज़न नौ किलो");
  await record(page, "speak");
  await expect(page.getByTestId("wrong-child")).toBeVisible();
  await expect(page.getByTestId("readback-yes")).toBeDisabled();
  await page.getByTestId("readback-no").click();

  // ---- the speech service fails: a bilingual message, and the keypad still works
  await page.unroute("**/api/v1/voice/asr**");
  await page.route("**/api/v1/voice/asr**", (route) => route.fulfill({ status: 500, json: { detail: "boom" } }));
  await record(page, "speak");
  await expect(page.getByRole("alert").filter({ hasText: /type|टाइप|say it again/ }).first()).toBeVisible({ timeout: 20_000 });
  await page.getByRole("button", { name: "9", exact: true }).click();
  await expect(page.getByTestId("value-weight")).toHaveText("8.19");
});
