"use client";

import { Activity, ArrowDownToLine, BarChart3, FlaskConical, LoaderCircle, Play, Plus, Shield, Trash2, Users } from "lucide-react";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import {
  api, type ApiBody, type AuditEvent, dateLabel, errorLabel, type EvalRun, type Job, json, type Member, messageOf,
  pending, type Role, roleName, type User, type Workspace,
} from "../lib/api";
import { Empty, ErrorNote, Modal, Status } from "./ui";

const roles = Object.entries(roleName) as [Role, string][];

export function Administration({ workspace, user }: { workspace: Workspace; user: User }) {
  const [members, setMembers] = useState<Member[]>([]);
  const [loading, setLoading] = useState(true);
  const [failure, setFailure] = useState("");
  const [open, setOpen] = useState(false);
  const [member, setMember] = useState<Member | null>(null);
  const [busy, setBusy] = useState(false);
  const prefix = `/workspaces/${workspace.id}/members`;

  const refresh = useCallback(async (signal?: AbortSignal) => {
    try { setMembers(await api<Member[]>(prefix, { signal })); }
    catch (error) { if (!signal?.aborted) setFailure(messageOf(error)); }
    finally { if (!signal?.aborted) setLoading(false); }
  }, [prefix]);
  useEffect(() => {
    const controller = new AbortController();
    void refresh(controller.signal);
    return () => controller.abort();
  }, [refresh]);

  async function roleChange(item: Member, role: Role) {
    setBusy(true); setFailure("");
    try { await api(`${prefix}/${item.id}`, json<ApiBody<"MembershipChange">>("PATCH", { role })); await refresh(); }
    catch (error) { setFailure(messageOf(error)); }
    finally { setBusy(false); }
  }

  async function remove() {
    if (!member) return;
    setBusy(true); setFailure("");
    try { await api(`${prefix}/${member.id}`, json("DELETE")); setMember(null); await refresh(); }
    catch (error) { setFailure(messageOf(error)); setMember(null); }
    finally { setBusy(false); }
  }

  return <section className="section-page">
    <header className="page-heading"><div><div className="eyebrow"><Shield size={14} /> Acceso al espacio</div>
      <h1>Administración</h1><p>Gestioná quién puede consultar, editar o auditar este espacio.</p></div>
      <button className="button primary" onClick={() => setOpen(true)}><Plus size={18} /> Agregar miembro</button>
    </header>
    {failure && <ErrorNote>{failure}</ErrorNote>}
    <div className="table-card">
      <div className="table-tools"><h2><Users size={17} /> Miembros</h2><span>{members.length}</span></div>
      {loading && <p className="loading" role="status"><LoaderCircle size={18} className="spin" /> Cargando miembros…</p>}
      <ul className="member-list">
        {members.map((item) => <li key={item.id}><span className="avatar member-avatar">{item.username.slice(0, 2).toUpperCase()}</span>
          <strong>{item.username}{item.id === user.id && <small> · Vos</small>}</strong>
          {item.id === user.id ? <span className="member-role">{roleName[item.role]}</span> :
            <select aria-label={`Rol de ${item.username}`} value={item.role} disabled={busy} onChange={(event) => roleChange(item, event.target.value as Role)}>
              {roles.map(([role, title]) => <option key={role} value={role}>{title}</option>)}</select>}
          {item.id !== user.id && <button className="icon-button danger-text" aria-label={`Quitar a ${item.username}`}
            onClick={() => setMember(item)}><Trash2 size={17} /></button>}
        </li>)}
      </ul>
    </div>
    <Audit workspace={workspace} />
    {open && <AddMember prefix={prefix} close={() => setOpen(false)} done={() => { setOpen(false); void refresh(); }} />}
    {member && <Modal title="Quitar acceso" onClose={() => setMember(null)}>
      <p>«{member.username}» perderá acceso a los documentos y conversaciones de este espacio.</p>
      <div className="modal-actions"><button className="button" onClick={() => setMember(null)}>Cancelar</button>
        <button className="button danger" onClick={remove} disabled={busy}>Quitar acceso</button></div>
    </Modal>}
  </section>;
}

function AddMember({ prefix, close, done }: { prefix: string; close: () => void; done: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [newUser, setNewUser] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    setBusy(true); setError("");
    try {
      await api(prefix, json<ApiBody<"MembershipInput">>("POST", {
        username: String(data.get("username") ?? ""), role: data.get("role") as Role,
        ...(newUser ? { password: String(data.get("password") ?? "") } : {}),
      }));
      done();
    } catch (error) { setError(messageOf(error)); }
    finally { setBusy(false); }
  }
  return <Modal title="Agregar miembro" onClose={close}>
    <form className="form-stack" onSubmit={submit}>
      <label>Usuario<input name="username" required minLength={3} maxLength={40} autoFocus /></label>
      <label>Rol<select name="role" defaultValue="reader">{roles.map(([role, label]) => <option key={role} value={role}>{label}</option>)}</select></label>
      <label className="checkbox-label"><input type="checkbox" checked={newUser} onChange={(event) => setNewUser(event.target.checked)} /> Crear una cuenta local para este usuario</label>
      {newUser && <label>Contraseña inicial<input name="password" type="password" autoComplete="new-password" required minLength={12} maxLength={128} /></label>}
      {error && <ErrorNote>{error}</ErrorNote>}
      <button className="button primary" disabled={busy}>{busy ? "Guardando…" : "Guardar miembro"}</button>
    </form>
  </Modal>;
}

const actionNames: Record<string, string> = {
  "workspace.created": "Espacio creado", "membership.updated": "Acceso actualizado", "membership.removed": "Acceso retirado",
  "document.uploaded": "Archivo cargado", "document.retired": "Documento retirado", "ingest.completed": "Índice publicado",
  "chat.completed": "Consulta completada", "job.failed": "Trabajo fallido", "question.submitted": "Consulta enviada",
  "eval.started": "Evaluación iniciada", "eval.completed": "Evaluación completada", "ingestion.retry": "Ingesta reintentada",
  "ingestion.cancel": "Ingesta cancelada", "ingestion.reindex": "Reindexación solicitada", "conversation.deleted": "Conversación eliminada",
};

function Audit({ workspace }: { workspace: Workspace }) {
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [offset, setOffset] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    api<AuditEvent[]>(`/workspaces/${workspace.id}/audit?offset=${offset}`, { signal: controller.signal }).then(setEvents)
      .catch((error) => { if (!controller.signal.aborted) setError(messageOf(error)); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [workspace.id, offset]);
  return <div className="table-card audit-card"><div className="table-tools"><h2><Activity size={17} /> Actividad del espacio</h2></div>
    {error ? <ErrorNote>{error}</ErrorNote> : loading ? <p className="loading" role="status">Cargando actividad…</p>
      : events.length ? <ul className="audit-list">{events.slice(0, 100).map((item) => <li key={item.id}>
        <span><strong>{actionNames[item.action] ?? item.action}</strong><small title={item.object_id}>{item.username} · {item.object_id.slice(0, 8)}</small></span>
        <time dateTime={new Date(item.created * 1000).toISOString()}>{dateLabel(item.created)}</time></li>)}</ul>
        : <p className="no-results">Aún no hay actividad registrada.</p>}
    {(offset > 0 || events.length === 100) && <div className="pagination">
      <button className="button small" disabled={offset === 0} onClick={() => setOffset(offset - 100)}>Anterior</button>
      <button className="button small" disabled={events.length < 100} onClick={() => setOffset(offset + 100)}>Siguiente</button>
    </div>}
  </div>;
}

export function Evaluation({ workspace }: { workspace: Workspace }) {
  const [runs, setRuns] = useState<EvalRun[]>([]);
  const [job, setJob] = useState<Job | null>(null);
  const [full, setFull] = useState(false);
  const [failure, setFailure] = useState("");
  const [loading, setLoading] = useState(true);
  const [starting, setStarting] = useState(false);
  const path = `/workspaces/${workspace.id}`;

  const refresh = useCallback(async (signal?: AbortSignal) => {
    try {
      const [history, jobs] = await Promise.all([
        api<EvalRun[]>(path + "/eval-runs", { signal }), api<Job[]>(path + "/jobs", { signal }),
      ]);
      setRuns(history); setJob(jobs.find((item) => item.kind === "eval") ?? null);
    } catch (error) { if (!signal?.aborted) setFailure(messageOf(error)); }
    finally { if (!signal?.aborted) setLoading(false); }
  }, [path]);

  useEffect(() => {
    const controller = new AbortController();
    void refresh(controller.signal);
    return () => controller.abort();
  }, [refresh]);
  const running = pending(job);
  useEffect(() => {
    if (!running) return;
    const ctrl = new AbortController();
    const timer = setInterval(() => void refresh(ctrl.signal), 1450);
    return () => { clearInterval(timer); ctrl.abort(); };
  }, [running, refresh]);

  async function start() {
    setStarting(true); setFailure("");
    try {
      await api("/eval-runs", json<ApiBody<"EvalInput">>("POST", { workspace_id: workspace.id, full }));
      await refresh();
    } catch (error) { setFailure(messageOf(error)); }
    finally { setStarting(false); }
  }
  const report = runs[0]?.report;
  const decimal = (v: number) => new Intl.NumberFormat("es-AR", { maximumFractionDigits: 1 }).format(v);
  const metrics = report ? [
    ["Recall@5 híbrido", decimal(report.recall_at_5.hybrid * 100) + "%"],
    ["Citas válidas", report.valid_citations === null ? "Sin citas" : decimal(report.valid_citations * 100) + "%"],
    ["Abstención correcta", decimal(report.correct_abstention * 100) + "%"],
    ["P95 de recuperación", decimal(report.retrieval_p95_ms) + " ms"],
  ] : [];

  return <section className="section-page">
    <header className="page-heading"><div><div className="eyebrow"><FlaskConical size={14} /> Calidad de respuestas</div>
      <h1>Evaluaciones</h1><p>Medí recuperación, citas y abstenciones con un corpus sintético aislado.</p></div></header>
    <div className="evaluation-controls">
      <label><span className="sr-only">Conjunto de evaluación</span><select value={full ? "full" : "quick"} onChange={(event) => setFull(event.target.value === "full")}>
        <option value="quick">Muestra rápida · 10 preguntas</option><option value="full">Conjunto completo · 80 preguntas</option></select></label>
      <button className="button primary" onClick={start} disabled={starting || running}><Play size={16} /> Ejecutar evaluación</button>
      {running && <span className="loading" role="status"><LoaderCircle size={17} className="spin" />
        {job?.phase.startsWith("evaluating:") ? "Evaluando " + job.phase.split(":")[1] : "Preparando corpus…"}</span>}
    </div>
    {failure && <ErrorNote>{failure}</ErrorNote>}
    {job?.status === "failed" && <ErrorNote>{errorLabel(job.error)}</ErrorNote>}
    {loading && <p className="loading" role="status">Cargando evaluaciones…</p>}
    {report && <><div className="metrics">{metrics.map(([label, value]) => <div key={label}><span>{label}</span><strong>{value}</strong></div>)}</div>
      <p className="form-note">Última ejecución · {report.cases} preguntas · {report.leaks} fugas en {report.isolation_probes} pruebas</p></>}
    {!loading && !report && <Empty title="Todavía no hay evaluaciones"><p>Ejecutá una prueba para ver las métricas del modelo activo.</p></Empty>}
    {runs.length > 0 && <div className="table-card"><div className="table-tools"><h2><BarChart3 size={17} /> Ejecuciones</h2></div>
      <ul className="eval-list">{runs.map((run) => <li key={run.id}><span><strong>{run.dataset}</strong><small>{run.model} · {dateLabel(run.created)}</small></span>
        <Status value="succeeded" /><a href={`/v1/eval-runs/${run.id}/export`} download className="button small"><ArrowDownToLine size={15} /> Exportar JSON</a>
      </li>)}</ul>
    </div>}
    {workspace.role === "auditor" && <Audit workspace={workspace} />}
  </section>;
}
