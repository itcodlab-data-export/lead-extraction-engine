import { expect, test } from "@playwright/test";
import { audit, login, watchErrors } from "./audit";

test("client workspace screens: live data, Apple-clean, 0% Claude", async ({ page }) => {
  const errors = watchErrors(page);
  await login(page, "admin");

  await expect(page.getByText("Northwind Growth")).toBeVisible();
  await expect(page.getByTestId("credit-bar").getByText("Available")).toBeVisible();
  await audit(page, "overview");

  await page.goto("/campaigns");
  await expect(page.getByTestId("campaign-row").first()).toBeVisible();
  await page.getByTestId("campaign-row").first().click();
  await expect(page.getByTestId("sheet")).toBeVisible();
  await expect(page.getByTestId("event-feed").locator("li").first()).toBeVisible();      // SSE replay delivered live events
  await expect(page.getByText("Live stream")).toBeVisible();
  await audit(page, "campaign-drawer");
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "New campaign" }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await audit(page, "campaign-builder");
  await page.keyboard.press("Escape");

  await page.goto("/leads");
  await expect(page.getByTestId("lead-row").first()).toBeVisible();
  await page.getByRole("tab", { name: "New" }).click();
  await page.getByTestId("lead-row").first().click();
  await expect(page.getByTestId("lock-panel")).toContainText("Locked to you");
  await audit(page, "lead-sheet");
  await page.keyboard.press("Escape");
  await audit(page, "leads");

  await page.goto("/integrations");
  await expect(page.getByTestId("integration").first()).toBeVisible();
  await audit(page, "integrations");

  await page.goto("/insights");
  await expect(page.getByText("Delivered vs rejected")).toBeVisible();
  await expect(page.locator(".recharts-surface").first()).toBeVisible();
  await audit(page, "insights");

  await page.goto("/settings");
  await expect(page.getByText("rival.example.com")).toBeVisible();
  await audit(page, "settings");

  expect(errors, "console/page errors").toEqual([]);
});

test("super admin panel + read-only developer console", async ({ page }) => {
  const errors = watchErrors(page);
  await login(page, "super");
  await page.goto("/admin");
  await expect(page.getByTestId("tenant-row").first()).toBeVisible();
  await audit(page, "admin-tenants");
  await page.getByRole("button", { name: "Grant credits" }).first().click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.keyboard.press("Escape");
  await page.getByRole("tab", { name: "Connector radar" }).click();
  await expect(page.getByText("Runs 24h")).toBeVisible();
  await audit(page, "admin-radar");
  await page.getByRole("tab", { name: "Developer console" }).click();
  await expect(page.getByTestId("dev-console").getByText("SIG-40", { exact: true })).toBeVisible();
  await expect(page.getByText("QA_SEED")).toBeVisible();
  await audit(page, "admin-console");
  expect(errors, "console/page errors").toEqual([]);
});
