import { expect, test, type Page } from "@playwright/test";
import type axe from "axe-core";
import fs from "node:fs/promises";
import path from "node:path";

async function login(page: Page) {
  await page.goto("/");
  await page.getByLabel("Usuario", { exact: true }).fill("browser-admin");
  await page.getByLabel("Contraseña", { exact: true }).fill("local-synthetic-credentials");
  await page.getByRole("button", { name: "Iniciar sesión" }).click();
  await expect(page.getByRole("navigation", { name: "Principal" })).toBeVisible();
}

async function addDocument(page: Page, title: string, name: string, text: string) {
  await page.getByRole("button", { name: "Biblioteca", exact: true }).click();
  await page.getByRole("button", { name: "Agregar documento" }).click();
  await page.getByRole("dialog").getByLabel("Título").fill(title);
  await page.locator("input[type=file]").setInputFiles({ name, mimeType: "text/plain", buffer: Buffer.from(text) });
  await page.getByRole("button", { name: "Subir documento" }).click();
  await expect(page.getByRole("button", { name: new RegExp(title + ".*Disponible") })).toBeVisible();
}

async function ask(page: Page, question: string) {
  const box = page.getByRole("textbox", { name: "Tu pregunta" });
  await box.fill(question);
  await box.press("Enter");
}

test("flags contradicting current sources and cites both", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await login(page);
  await addDocument(page, "Norma de viáticos", "norma-viaticos.md",
    "La rendición de viáticos locales debe presentarse dentro de 5 días hábiles contados desde el regreso.");
  await addDocument(page, "Guía de viáticos", "guia-viaticos.txt",
    "La rendición de viáticos locales debe presentarse dentro de 7 días hábiles contados desde el regreso.");
  await page.getByRole("button", { name: "Asistente", exact: true }).click();
  await page.getByRole("button", { name: "Nueva conversación" }).click();
  await ask(page, "¿Cuántos días hábiles hay para la rendición de viáticos locales?");
  const notice = page.getByRole("note", { name: "Fuentes en conflicto" });
  await expect(notice).toContainText("no coinciden");
  await expect(notice).toContainText("5 días hábiles");
  await expect(notice).toContainText("7 días hábiles");
  const citations = page.getByLabel("Citas");
  await expect(citations.getByRole("button", { name: /Norma de viáticos/ })).toBeVisible();
  await expect(citations.getByRole("button", { name: /Guía de viáticos/ })).toBeVisible();
  await page.addScriptTag({ path: path.join(__dirname, "../node_modules/axe-core/axe.min.js") });
  const audit = await page.evaluate(() => (window as typeof window & { axe: typeof axe }).axe.run(
    ".message-list", { runOnly: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"] }));
  expect(audit.violations.map(({ id }) => id)).toEqual([]);
  if (process.env.KH_CAPTURE_DIR) {
    await fs.mkdir(process.env.KH_CAPTURE_DIR, { recursive: true });
    await page.screenshot({ path: path.join(process.env.KH_CAPTURE_DIR, "conflict-1440.png"), animations: "disabled" });
  }
});

test("keeps a follow-up turn and its cited answer in the same conversation", async ({ page }) => {
  await login(page);
  await addDocument(page, "Plazos de pago", "plazos-pago.md",
    "Las facturas ordinarias se pagan a los 30 dias de recibidas.\n\nEl transporte urgente se paga a los 15 dias de recibido.");
  await page.getByRole("button", { name: "Asistente", exact: true }).click();
  await page.getByRole("button", { name: "Nueva conversación" }).click();
  await ask(page, "¿A los cuántos días se pagan las facturas ordinarias recibidas?");
  await expect(page.getByText("Las facturas ordinarias se pagan a los 30 dias de recibidas.", { exact: true })).toBeVisible();
  await ask(page, "¿Y el transporte urgente?");
  await expect(page.getByText("El transporte urgente se paga a los 15 dias de recibido.", { exact: true })).toBeVisible();
  await expect(page.getByRole("article")).toHaveCount(2);
});
