import type { components } from "./generated-api";

export type ApiBody<Name extends keyof components["schemas"]> = components["schemas"][Name];
export type Role = ApiBody<"MembershipInput">["role"];
export type User = { id: string; username: string; operator: number };
export type Workspace = { id: string; name: string; role: Role };
export type Runtime = {
  available: boolean;
  provider: "extractive" | "ollama";
  model: string;
  embedding: string;
  max_file_mb: number;
};
export type Doc = {
  id: string;
  title: string;
  category: string;
  created: number;
  active_version_id: string | null;
  version_id: string;
  ordinal: number;
  status: string;
  error: string | null;
  filename: string;
  model_id: string | null;
  page_count: number;
  job_id: string;
  job_status: string;
};
export type Version = Pick<Doc, "ordinal" | "status" | "filename" | "page_count" | "error" |
  "model_id" | "job_id" | "job_status"> & { id: string; created: number };
export type Source = {
  id: string;
  version_id: string;
  document_id: string;
  page: number;
  start_offset: number;
  end_offset: number;
  text: string;
  title: string;
  category: string;
  ordinal: number;
  filename: string;
  quote?: string;
};
export type PageText = { text: string; page_count: number };
export type Conversation = { id: string; title: string; created: number };
export type Message = {
  id: string;
  role: "user" | "assistant";
  content: string;
  outcome: "question" | "grounded" | "insufficient" | "withdrawn";
  /** Discrepancy between current sources, detected by the server; empty when none. */
  notice?: string;
  created: number;
  citations: Source[];
};
export type Job = {
  id: string;
  kind: "chat" | "ingest" | "eval";
  phase: string;
  status: "queued" | "running" | "succeeded" | "failed" | "cancelled";
  error: string | null;
  seq: number;
  attempts: number;
  created: number;
  result_id: string | null;
};
export type Member = { id: string; username: string; role: Role };
export type AuditEvent = { id: string; username: string; action: string; object_id: string; created: number };
export type Report = {
  dataset: string;
  model: string;
  cases: number;
  recall_at_5: { lexical: number; vector: number; hybrid: number };
  correct_abstention: number;
  valid_citations: number | null;
  leaks: number;
  isolation_probes: number;
  retrieval_p95_ms: number;
};
export type EvalRun = { id: string; created: number; model: string; dataset: string; report: Report };

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) {
    super(message);
    this.name = "ApiError";
  }
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  if (options.body && !(options.body instanceof FormData)) headers.set("Content-Type", "application/json");
  if (options.method && !["GET", "HEAD"].includes(options.method)) headers.set("X-knowledgehub-client", "local");
  let response: Response;
  try {
    response = await fetch("/v1" + path, { ...options, headers, cache: "no-store" });
  } catch (error) {
    if (error instanceof Error && error.name === "AbortError") throw error;
    throw new ApiError(0, "offline", "No se pudo conectar con KnowledgeHub. Revisá que esté en ejecución.");
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new ApiError(response.status, body?.code ?? "http_error", body?.message ?? "La operación no se pudo completar.");
  }
  return response.status === 204 ? undefined as T : response.json();
}

export function json<T = unknown>(method: string, body?: T): RequestInit {
  return { method, body: body === undefined ? undefined : JSON.stringify(body) };
}

export function pending(job: Job | null | undefined): boolean {
  return job?.status === "queued" || job?.status === "running";
}

export const roleName: Record<Role, string> = {
  admin: "Administrador", editor: "Editor", reader: "Lector", auditor: "Auditor",
};
export const statusName: Record<string, string> = {
  pending: "En cola", queued: "En cola", starting: "Iniciando", running: "Procesando",
  parsing: "Extrayendo texto", indexing: "Indexando", ready: "Disponible", retired: "Archivada",
  cancelled: "Cancelado", failed: "Falló", done: "Completado", succeeded: "Completado",
  retrieving: "Buscando fuentes", generating: "Preparando respuesta", verifying: "Verificando citas",
};
const errors: Record<string, string> = {
  requires_ocr: "El PDF no contiene texto extraíble. Subí una versión con texto seleccionable.",
  invalid_pdf: "El archivo PDF está dañado o usa una estructura incompatible.",
  encrypted_pdf: "El PDF está protegido. Subí una copia desbloqueada.",
  empty_text: "El archivo no contiene texto.",
  model_missing: "Falta un modelo en Ollama. Instalalo y reintentá.",
  model_unavailable: "Ollama no responde. Revisá el servicio local y reintentá.",
  access_changed: "Los permisos cambiaron durante la operación.",
  lease_expired: "El worker perdió la conexión durante el procesamiento.",
  text_limit: "El texto extraído supera el límite.",
  page_limit: "El PDF tiene más de 350 páginas.",
  eval_setup_failed: "No se pudo indexar el corpus de evaluación.",
};
export function errorLabel(code: string | null): string {
  return code ? errors[code] ?? "El procesamiento se interrumpió. Podés reintentarlo desde la biblioteca." : "";
}
export function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : "Ocurrió un error inesperado.";
}
export function dateLabel(epoch: number): string {
  return new Intl.DateTimeFormat("es-AR", { day: "numeric", month: "short", year: "numeric" }).format(epoch * 1000);
}
