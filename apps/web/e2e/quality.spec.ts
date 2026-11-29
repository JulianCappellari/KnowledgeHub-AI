import { expect, test } from "@playwright/test";
import type axe from "axe-core";
import fs from "node:fs/promises";
import path from "node:path";

test("checks accessibility of sign-in, assistant, library and upload dialog", async ({ page }) => {
  const violations: { screen: string; id: string; selectors: unknown[] }[] = [];
  const check = async (name: string) => {
    await page.addScriptTag({ path: path.join(__dirname, "../node_modules/axe-core/axe.min.js") });
    const outcome = await page.evaluate(() => {
      const audit = (window as typeof window & { axe: typeof axe }).axe;
      return audit.run({ runOnly: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"] });
    });
    violations.push(...outcome.violations.map(({ id, nodes }) => ({ screen: name, id, selectors: nodes.map((node) => node.target) })));
  };
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Entrá a tu archivo." })).toBeVisible();
  await check("sign-in");
  await page.getByRole("textbox", { name: "Usuario", exact: true }).fill("browser-admin");
  await page.getByLabel("Contraseña", { exact: true }).fill("local-synthetic-credentials");
  await page.getByRole("button", { name: "Iniciar sesión" }).click();
  await expect(page.getByRole("heading", { name: /Preguntá a tus/ })).toBeVisible();
  await check("assistant");
  await page.getByRole("button", { name: "Biblioteca", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Biblioteca" })).toBeVisible();
  await check("library");
  await page.getByRole("button", { name: "Agregar documento" }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await check("upload");
  expect(violations).toEqual([]);
});

test("records local navigation and asset measurements", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.addInitScript(() => {
    const state = window as typeof window & { khPerf?: { lcp: number; cls: number } };
    state.khPerf = { lcp: 0, cls: 0 };
    new PerformanceObserver((records) => {
      const newest = records.getEntries().at(-1);
      if (newest && state.khPerf) state.khPerf.lcp = newest.startTime;
    }).observe({ type: "largest-contentful-paint", buffered: true });
    new PerformanceObserver((records) => {
      for (const entry of records.getEntries()) {
        const shift = entry as PerformanceEntry & { hadRecentInput: boolean; value: number };
        if (!shift.hadRecentInput && state.khPerf) state.khPerf.cls += shift.value;
      }
    }).observe({ type: "layout-shift", buffered: true });
  });
  const runs = [];
  for (let index = 0; index < 3; index++) {
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "Entrá a tu archivo." })).toBeVisible();
    await expect.poll(() => page.evaluate(
      () => (window as typeof window & { khPerf?: { lcp: number } }).khPerf?.lcp ?? 0
    )).toBeGreaterThan(0);
    runs.push(await page.evaluate(() => {
      const nav = performance.getEntriesByType("navigation")[0] as PerformanceNavigationTiming;
      const assets = performance.getEntriesByType("resource") as PerformanceResourceTiming[];
      const js = assets.filter((entry) => new URL(entry.name).pathname.endsWith(".js"));
      const css = assets.filter((entry) => new URL(entry.name).pathname.endsWith(".css"));
      const state = window as typeof window & { khPerf?: { lcp: number; cls: number } };
      const count = (entries: PerformanceResourceTiming[]) => entries.reduce((total, entry) => total + entry.encodedBodySize, 0);
      return { dcl_ms: Math.round(nav.domContentLoadedEventEnd), lcp_ms: Math.round(state.khPerf?.lcp ?? 0),
        cls: state.khPerf?.cls ?? 0, js_body_bytes: count(js), css_body_bytes: count(css) };
    }));
  }
  if (process.env.KH_CAPTURE_DIR) {
    await fs.mkdir(process.env.KH_CAPTURE_DIR, { recursive: true });
    const target = path.join(process.env.KH_CAPTURE_DIR, "../evaluation/browser-lab.json");
    await fs.mkdir(path.dirname(target), { recursive: true });
    await fs.writeFile(target, JSON.stringify({ viewport: "1440x900", browser: "Chrome", surface: "sign-in", runs }, null, 2) + "\n");
  }
});
