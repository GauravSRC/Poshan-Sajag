// End-to-end run against the production build and a throw-away database.
// Needs the backend virtualenv (scripts/dev creates it). `npm run e2e`.
import { defineConfig } from "@playwright/test";
import { existsSync } from "node:fs";
import { join } from "node:path";

const backend = join(import.meta.dirname, "..", "backend");
const venvPython = [join(backend, ".venv", "Scripts", "python.exe"), join(backend, ".venv", "bin", "python")].find((p) => existsSync(p));
const python = venvPython ? `"${venvPython}"` : "python";

export default defineConfig({
  testDir: "./e2e",
  timeout: 120_000,
  expect: { timeout: 15_000 },
  workers: 1,
  reporter: "list",
  use: {
    baseURL: "http://localhost:4173", viewport: { width: 360, height: 640 }, locale: "hi-IN",
    // a synthetic microphone, so voice flows run on machines without one
    permissions: ["microphone"],
    launchOptions: { args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", "--autoplay-policy=no-user-gesture-required"] },
  },
  webServer: [
    {
      command: `${python} -m uvicorn poshan.api.main:app --host 127.0.0.1 --port 8000`,
      cwd: backend,
      url: "http://127.0.0.1:8000/ready",
      env: { DATABASE_URL: "sqlite:///./e2e.db", LLM_PROVIDER: "none", VOICE_PROVIDER_ORDER: "mock,browser", RATE_LIMIT_PER_MINUTE: "200", ALLOWED_ORIGINS: "http://localhost:4173", APP_ENV: "dev", PYTHONIOENCODING: "utf-8" },
      timeout: 90_000,
      reuseExistingServer: false,
    },
    {
      command: "npm run build && npm run preview -- --strictPort", url: "http://localhost:4173", timeout: 180_000, reuseExistingServer: false,
      env: { VITE_API_BASE_URL: "" }, // same origin through the preview proxy, whatever a local .env says
    },
  ],
});
