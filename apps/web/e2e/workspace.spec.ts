import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs/promises";
import path from "node:path";

async function login(page: Page, user = "browser-admin", password = "local-synthetic-credentials") {
  await page.goto("/");
  await page.getByLabel("Usuario", { exact: true }).fill(user);
  await page.getByLabel("Contraseña", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Iniciar sesión" }).click();
  await expect(page.getByRole("navigation", { name: "Principal" })).toBeVisible();
}

const proof = process.env.KH_CAPTURE_DIR;
async function capture(page: Page, name: string) {
  if (!proof) return;
  await fs.mkdir(proof, { recursive: true });
  await page.screenshot({ path: path.join(proof, name + ".png"), fullPage: true, animations: "disabled" });
}

test("answers with a PDF source, navigates its pages and restores the chat", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await login(page);
  const suggestion = page.getByRole("button", { name: "Aprobación de compras" });
  await expect(suggestion).toBeVisible();
  await capture(page, "assistant-1440");
  await suggestion.click();
  await expect(page.getByRole("textbox", { name: "Tu pregunta" })).toHaveValue("¿Quién aprueba las compras menores?");
  await page.getByRole("textbox", { name: "Tu pregunta" }).press("Enter");
  await expect(page.getByText("El responsable de área aprueba las compras menores o iguales a 50 000 pesos.", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: /1 Manual de compras p\. 1/ }).click();
  await expect(page.getByText("Página 1 de 10")).toBeVisible();
  await expect(page.getByRole("complementary", { name: "Fuentes" }).locator("mark")).toHaveText("El responsable de área aprueba las compras menores o iguales a 50 000 pesos.");
  await capture(page, "citation-1440");
  await page.getByRole("button", { name: "Página siguiente" }).click();
  await expect(page.getByText("Página 2 de 10")).toBeVisible();
  await page.getByRole("button", { name: "Cerrar fuente" }).click();
  await expect(page.getByRole("button", { name: /1 Manual de compras/ })).toBeFocused();
  await page.reload();
  await page.getByRole("button", { name: "¿Quién aprueba las compras menores?", exact: true }).click();
  await expect(page.getByText("Con fuentes")).toBeVisible();
  expect(errors).toEqual([]);
});

test("uploads, indexes, finds and withdraws a document", async ({ page }) => {
  await login(page);
  await page.getByRole("button", { name: "Biblioteca", exact: true }).click();
  await page.getByRole("button", { name: "Agregar documento" }).click();
  await page.getByRole("dialog").getByLabel("Título").fill("Protocolo de laboratorio");
  await page.getByRole("dialog").getByLabel("Categoría").fill("Prueba local");
  await page.locator("input[type=file]").setInputFiles({
    name: "protocolo.txt", mimeType: "text/plain",
    buffer: Buffer.from("El calibrador de laboratorio se guarda en el armario violeta."),
  });
  await page.getByRole("button", { name: "Subir documento" }).click();
  await expect(page.getByRole("button", { name: /Protocolo de laboratorio.*Disponible/ })).toBeVisible();
  await capture(page, "library-1440");
  await page.getByRole("button", { name: "Búsqueda", exact: true }).click();
  await page.getByRole("textbox", { name: "Términos de búsqueda" }).fill("calibrador laboratorio");
  await page.getByRole("button", { name: "Buscar", exact: true }).click();
  await page.getByRole("button", { name: /Protocolo de laboratorio.*calibrador/ }).click();
  await expect(page.getByRole("complementary", { name: "Fuentes" }).locator("mark")).toContainText("armario violeta");
  await page.getByRole("button", { name: "Biblioteca", exact: true }).click();
  await page.getByRole("button", { name: /Protocolo de laboratorio.*Disponible/ }).click();
  await page.getByRole("button", { name: "Retirar documento" }).click();
  await page.getByRole("button", { name: "Confirmar retiro" }).click();
  await expect(page.getByRole("button", { name: /Protocolo de laboratorio/ })).toHaveCount(0);
});

test("keeps the live procedure after a failed revision, then withdraws old answers after publication", async ({ page }) => {
  const title = "Regla de repuestos CAT-77";
  const question = "¿Dónde se retira el repuesto CAT-77?";
  const oldRule = "El repuesto CAT-77 se retira en el Depósito Anaranjado.";
  const activeRule = "El repuesto CAT-77 se retira en el Depósito Sur.";
  const assistant = page.getByRole("button", { name: "Asistente", exact: true });
  const library = page.getByRole("button", { name: "Biblioteca", exact: true });
  const details = page.getByRole("dialog", { name: title });
  const upload = page.locator("input[type=file]");
  const send = async () => {
    const composer = page.getByRole("textbox", { name: "Tu pregunta" });
    await composer.fill(question);
    await composer.press("Enter");
  };
  const replace = async (filename: string, mimeType: string, content: string) => {
    await details.getByRole("button", { name: "Nueva versión" }).click();
    await upload.setInputFiles({ name: filename, mimeType, buffer: Buffer.from(content) });
    await page.getByRole("button", { name: "Subir documento" }).click();
  };

  await login(page);
  await library.click();
  await page.getByRole("button", { name: "Agregar documento" }).click();
  await page.getByRole("dialog").getByLabel("Título").fill(title);
  await upload.setInputFiles({ name: "regla-cat77-v1.md", mimeType: "text/markdown", buffer: Buffer.from(oldRule) });
  await page.getByRole("button", { name: "Subir documento" }).click();
  await expect(page.getByRole("button", { name: /Regla de repuestos CAT-77.*Disponible/ })).toBeVisible();
  await assistant.click();
  await send();
  await expect(page.getByText(oldRule, { exact: true })).toBeVisible();

  await library.click();
  await page.getByRole("button", { name: /Regla de repuestos CAT-77.*Disponible/ }).click();
  await replace("regla-cat77-truncada.pdf", "application/pdf", "%PDF-1.4\nArchivo truncado");
  await page.getByRole("button", { name: /Regla de repuestos CAT-77.*Falló/ }).click();
  await expect(details.getByText("Versión 1 · Vigente")).toBeVisible();
  await expect(details.getByText(/El archivo PDF está dañado/)).toBeVisible();
  await details.getByRole("button", { name: "Cerrar", exact: true }).click();
  await assistant.click();
  await expect(page.getByText(oldRule, { exact: true })).toBeVisible();

  await library.click();
  await page.getByRole("button", { name: /Regla de repuestos CAT-77.*Falló/ }).click();
  await replace("regla-cat77-v3.md", "text/markdown", activeRule);
  await expect(page.getByRole("button", { name: /Regla de repuestos CAT-77.*Disponible/ })).toBeVisible();
  await assistant.click();
  await expect(page.getByText(/Esta respuesta ya no está disponible porque cambió la vigencia/)).toBeVisible();
  await expect(page.getByText(oldRule, { exact: true })).toHaveCount(0);
  await send();
  await expect(page.getByText(activeRule, { exact: true })).toBeVisible();
  await page.getByRole("button", { name: /1 Regla de repuestos CAT-77/ }).click();
  const source = page.getByRole("complementary", { name: "Fuentes" });
  await expect(source.getByText(/Versión 3/)).toBeVisible();
  await expect(source.locator("mark")).toHaveText(activeRule);
  await capture(page, "acceptance-current-revision");
});

test("assigns and revokes access, and exports evaluation results", async ({ page, browser, baseURL }) => {
  await login(page);
  await page.getByRole("button", { name: "Administración", exact: true }).click();
  await page.getByRole("button", { name: "Agregar miembro" }).click();
  await page.getByRole("dialog").getByLabel("Usuario", { exact: true }).fill("browser-reader");
  await page.getByRole("checkbox").check();
  await page.getByLabel("Contraseña inicial").fill("local-reader-credentials");
  await page.getByRole("button", { name: "Guardar miembro" }).click();
  await expect(page.getByLabel("Rol de browser-reader")).toHaveValue("reader");
  const context = await browser.newContext({ baseURL });
  try {
    const reader = await context.newPage();
    await login(reader, "browser-reader", "local-reader-credentials");
    await expect(reader.getByRole("button", { name: "Administración" })).toHaveCount(0);
    await expect(reader.getByRole("button", { name: "Agregar documento" })).toHaveCount(0);
    await page.getByRole("button", { name: "Quitar a browser-reader" }).click();
    await page.getByRole("button", { name: "Quitar acceso", exact: true }).click();
    await reader.reload();
    await expect(reader.getByRole("heading", { name: "Todavía no tenés un espacio" })).toBeVisible();
  } finally { await context.close(); }
  await page.getByRole("button", { name: "Evaluaciones", exact: true }).click();
  await page.getByRole("button", { name: "Ejecutar evaluación" }).click();
  await expect(page.getByText("Recall@5 híbrido", { exact: true })).toBeVisible();
  await capture(page, "evaluation-1440");
  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "Exportar JSON" }).first().click();
  expect((await download).suggestedFilename()).toBe("knowledgehub-evaluation.json");
});

test("fits desktop, tablet and mobile and manages focus by keyboard", async ({ page }) => {
  await login(page);
  for (const width of [375, 768, 1024, 1440]) {
    await page.setViewportSize({ width, height: 850 });
    await expect(page.getByRole("heading", { name: /Preguntá a tus/ })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    await capture(page, "workspace-" + width);
  }
  await page.getByRole("button", { name: "Biblioteca", exact: true }).click();
  const opener = page.getByRole("button", { name: "Agregar documento" });
  await opener.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(opener).toBeFocused();
  await page.emulateMedia({ reducedMotion: "reduce" });
  expect(await opener.evaluate((node) => getComputedStyle(node).transitionDuration)).toBe("0s");
});
