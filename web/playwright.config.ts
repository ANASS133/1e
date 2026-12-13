import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "tests",
  workers: 1,
  reporter: "line",
  use: { baseURL: "http://127.0.0.1:8123", trace: "retain-on-failure" },
  webServer: {
    command:
      (process.platform === "win32"
        ? "..\\.venv\\Scripts\\python.exe"
        : "../.venv/bin/python") + " ../tests/browser_server.py",
    url: "http://127.0.0.1:8123/api/public",
    timeout: 90000,
  },
});
