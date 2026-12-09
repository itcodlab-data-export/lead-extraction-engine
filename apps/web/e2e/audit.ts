import { expect, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";

export const qa = JSON.parse(readFileSync(process.env.SIGNAL_QA_FILE ?? "/tmp/signal_qa.json", "utf8"));
const BANNED_RGB = ["rgb(250, 249, 246)", "rgb(245, 244, 239)", "rgb(217, 119, 87)", "rgb(204, 120, 92)"];

export function watchErrors(page: Page) {
  const errors: string[] = [];
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  page.on("pageerror", (e) => errors.push(String(e)));
  return errors;
}

export async function login(page: Page, who: "admin" | "member" | "super") {
  const u = qa.logins[who];
  await page.goto("/login");
  await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
  await audit(page, "login");
  await page.getByLabel("Workspace ID").fill(u.tenant_id);
  await page.getByLabel("Login").fill(u.login);
  await page.getByLabel("Password").fill(u.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL((url) => url.pathname === "/");
}

/** Apple-clean + 0%-Claude audit of the rendered page. */
export async function audit(page: Page, name: string) {
  await page.waitForLoadState("load");                       // not networkidle: the SSE stream stays open by design
  await page.waitForTimeout(400);
  const r = await page.evaluate((banned) => {
    const all = Array.from(document.querySelectorAll<HTMLElement>("body *"));
    const cs = (e: Element) => getComputedStyle(e);
    const bad: string[] = [];
    for (const e of all) {
      const s = cs(e);
      for (const v of [s.color, s.backgroundColor, s.borderTopColor]) if (banned.includes(v)) bad.push(`${e.tagName}:${v}`);
      if (s.backgroundImage.includes("gradient")) bad.push(`${e.tagName}:gradient`);
      if (typeof e.className === "string" && /animate-(ping|pulse)/.test(e.className)) bad.push(`${e.tagName}:animate`);
    }
    const infinite = document.getAnimations().filter((a) => a.effect?.getTiming().iterations === Infinity).length;
    const surfaces = all.filter((e) => cs(e).backgroundColor === "rgb(255, 255, 255)").length;
    return { bad, infinite, surfaces, body: cs(document.body).backgroundColor, overflow: document.documentElement.scrollWidth - window.innerWidth,
             text: document.body.innerText };
  }, BANNED_RGB);
  expect(r.body, `${name}: canvas`).toBe("rgb(245, 245, 247)");
  expect(r.surfaces, `${name}: white surfaces`).toBeGreaterThan(0);
  expect(r.bad, `${name}: banned colours/gradients/animation classes`).toEqual([]);
  expect(r.infinite, `${name}: infinite animations`).toBe(0);
  expect(r.overflow, `${name}: horizontal overflow px`).toBeLessThanOrEqual(0);
  expect(r.text, `${name}: banned copy`).not.toMatch(/\b(Claude|Anthropic)\b|AI magic/i);
  await page.screenshot({ path: `test-results/qa/${test_vp(page)}-${name}.png`, fullPage: true });
}

function test_vp(page: Page) { return page.viewportSize()?.width === 375 ? "375" : "1440"; }
