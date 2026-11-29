import { defineConfig, devices } from "@playwright/test";
import path from "node:path";

const root = path.resolve(__dirname, "../..");
const python = process.env.KH_TEST_PYTHON ?? (process.platform === "win32" ? ".venv\\Scripts\\python.exe" : "python");

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  reporter: "list",
  timeout: 30_000,
  use: {
    ...devices["Desktop Chrome"],
    viewport: { width: 1440, height: 900 },
    channel: process.env.KH_TEST_BROWSER === "bundled" ? undefined : "chrome",
    baseURL: "http://127.0.0.1:38120",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  webServer: {
    command: `"${python}" -m scripts.e2e_server`,
    cwd: root,
    url: "http://127.0.0.1:38120/health",
    reuseExistingServer: false,
    timeout: 20_000,
  },
});
