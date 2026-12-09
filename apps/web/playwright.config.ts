import { defineConfig } from "@playwright/test";

// Milestone 3 visual QA: both required viewports. Servers (FastAPI + Next) are started by the QA runbook.
export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  workers: 1,
  reporter: [["list"], ["junit", { outputFile: "test-results/playwright-junit.xml" }]],
  use: { baseURL: process.env.SIGNAL_WEB_URL ?? "http://localhost:3000", screenshot: "off", trace: "off" },
  projects: [
    { name: "desktop-1440", use: { viewport: { width: 1440, height: 900 } } },
    { name: "mobile-375", use: { viewport: { width: 375, height: 812 }, isMobile: true, hasTouch: true } },
  ],
});
