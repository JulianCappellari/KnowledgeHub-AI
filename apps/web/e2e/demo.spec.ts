import { expect, test } from "@playwright/test";
import fs from "node:fs/promises";
import path from "node:path";

const directory = process.env.KH_DEMO_DIR;

test("captures a local walkthrough from live application screens", async ({ page }) => {
  test.skip(!directory);
  if (!directory) return;
  await fs.mkdir(directory, { recursive: true });
  await page.setViewportSize({ width: 1280, height: 780 });
  let step = 0;
  async function capture(title: string, description: string) {
    const caption = await page.evaluateHandle(({ title, description }) => {
      const box = document.createElement("aside");
      Object.assign(box.style, {
        position: "fixed", zIndex: "100", bottom: "18px", left: "26px", right: "26px",
        padding: "13px 21px", background: "#142f26", border: "1px solid #52745c",
        color: "#f6f8eb", borderRadius: "10px", boxShadow: "0 10px 24px #132d2855",
      });
      const name = document.createElement("strong");
      name.style.cssText = "color:#d9f182;font-size:18px;display:block;margin-bottom:3px";
      name.textContent = title;
      const details = document.createElement("span");
      details.style.cssText = "font-size:14px";
      details.textContent = description;
      box.append(name, details);
      const dialog = document.querySelector("dialog[open]");
      if (dialog instanceof HTMLDialogElement) {
        box.style.position = "static";
        box.style.marginTop = "12px";
        dialog.append(box);
      } else document.body.append(box);
      return box;
    }, { title, description });
    await page.screenshot({ path: path.join(directory!, String(++step).padStart(2, "0") + ".png"), animations: "disabled" });
    await caption.evaluate((node) => node.remove());
    await caption.dispose();
  }
  await page.goto("/");
  await page.getByRole("heading", { name: "Entrá a tu archivo." }).waitFor();
  await capture("KnowledgeHub AI · Acceso local", "Cada cuenta tiene su propio historial y permisos por espacio.");
  await page.getByLabel("Usuario", { exact: true }).fill("browser-admin");
  await page.getByLabel("Contraseña", { exact: true }).fill("local-synthetic-credentials");
  await page.getByRole("button", { name: "Iniciar sesión" }).click();
  await page.getByRole("button", { name: "Aprobación de compras" }).waitFor();
  await capture("Asistente documental", "La vista principal reúne la consulta, el historial y las fuentes del espacio.");
  await page.getByRole("button", { name: "Biblioteca", exact: true }).click();
  await page.getByRole("button", { name: "Agregar documento" }).click();
  await page.getByLabel("Título").fill("Procedimiento de calibración");
  await page.locator("input[type=file]").setInputFiles({
    name: "calibracion.txt", mimeType: "text/plain",
    buffer: Buffer.from("El calibrador de laboratorio se guarda en el armario violeta."),
  });
  await capture("Carga documental", "Elegí PDF, TXT o Markdown y agregá un título y una categoría.");
  await page.getByRole("button", { name: "Subir documento" }).click();
  await expect(page.getByRole("button", { name: /Procedimiento de calibración.*Disponible/ })).toBeVisible();
  await capture("Biblioteca indexada", "El documento queda disponible para búsqueda después de completar la ingesta.");
  await page.getByRole("button", { name: "Asistente", exact: true }).click();
  await page.getByRole("button", { name: "Aprobación de compras" }).click();
  await page.getByRole("button", { name: "Enviar pregunta" }).click();
  await page.getByRole("button", { name: /1 Manual de compras/ }).waitFor();
  await capture("Respuesta citada", "La respuesta extractiva incluye una referencia a la evidencia que recuperó.");
  await page.getByRole("button", { name: /1 Manual de compras/ }).click();
  await expect(page.getByText("Página 1 de 10")).toBeVisible();
  await capture("Evidencia verificable", "Abrí la cita para leer el fragmento en la página del PDF original.");
  await page.getByRole("button", { name: "Cerrar fuente" }).click();
  await page.getByRole("textbox", { name: "Tu pregunta" }).fill("¿Cuál es la capital de Kazajistán?");
  await page.getByRole("button", { name: "Enviar pregunta" }).click();
  await expect(page.getByText(/No encontré evidencia suficiente/)).toBeVisible();
  await capture("Abstención", "Ante una pregunta que la biblioteca no puede responder, la app indica que no encontró evidencia.");
  for (const [title, name, days] of [["Norma de viáticos", "norma.md", 5], ["Guía de viáticos", "guia.txt", 7]] as const) {
    await page.getByRole("button", { name: "Biblioteca", exact: true }).click();
    await page.getByRole("button", { name: "Agregar documento" }).click();
    await page.getByLabel("Título").fill(title);
    await page.locator("input[type=file]").setInputFiles({ name, mimeType: "text/plain", buffer: Buffer.from(
      `La rendición de viáticos locales debe presentarse dentro de ${days} días hábiles contados desde el regreso.`) });
    await page.getByRole("button", { name: "Subir documento" }).click();
    await expect(page.getByRole("button", { name: new RegExp(title + ".*Disponible") })).toBeVisible();
  }
  await page.getByRole("button", { name: "Asistente", exact: true }).click();
  await page.getByRole("button", { name: "Nueva conversación" }).click();
  await page.getByRole("textbox", { name: "Tu pregunta" }).fill("¿Cuántos días hábiles hay para la rendición de viáticos locales?");
  await page.getByRole("button", { name: "Enviar pregunta" }).click();
  await expect(page.getByRole("note", { name: "Fuentes en conflicto" })).toBeVisible();
  await capture("Fuentes en conflicto", "Si dos documentos vigentes dicen cosas distintas, la app cita ambos y lo advierte.");
  await page.getByRole("button", { name: "Biblioteca", exact: true }).click();
  await page.getByRole("button", { name: "Agregar documento" }).click();
  await page.locator("input[type=file]").setInputFiles({ name: "roto.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4\nbroken") });
  await page.getByRole("button", { name: "Subir documento" }).click();
  await page.getByRole("button", { name: /roto.*Falló/ }).click();
  await expect(page.getByText(/archivo PDF está dañado/)).toBeVisible();
  await capture("Error recuperable", "Un PDF dañado queda identificado y se puede reintentar o reemplazar.");
  await page.getByRole("button", { name: "Cerrar", exact: true }).click();
  await page.getByRole("button", { name: "Evaluaciones", exact: true }).click();
  await page.getByRole("button", { name: "Ejecutar evaluación" }).click();
  await expect(page.getByText("Recall@5 híbrido")).toBeVisible();
  await capture("Evaluación reproducible", "Compará recuperación, citas, abstención y aislamiento. Exportá los resultados como JSON.");
  await page.getByRole("button", { name: "Administración", exact: true }).click();
  await expect(page.getByText("Actividad del espacio")).toBeVisible();
  await capture("Roles y auditoría", "La administración controla el acceso y registra acciones sin incluir el texto de documentos.");
});
