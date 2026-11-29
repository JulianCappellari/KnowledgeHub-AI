"use client";

import {
  Archive, ArrowDownToLine, ArrowRight, BookOpen, ChevronLeft, ChevronRight, FileText, FolderOpen,
  LoaderCircle, Plus, RefreshCw, Search, Square, Trash2, UploadCloud, X,
} from "lucide-react";
import { type FormEvent, useEffect, useRef, useState } from "react";
import {
  api, type ApiBody, dateLabel, type Doc, errorLabel, json, messageOf, type PageText,
  type Source, type Version, type Workspace,
} from "../lib/api";
import { Empty, ErrorNote, FileTile, Modal, Status } from "./ui";

export function Library({ workspace, docs, loading, refresh, editable, uploading, setUploading,
  inspect, setInspect, onDemo, demoBusy, maxFileMb,
}: {
  workspace: Workspace; docs: Doc[]; loading: boolean; refresh: () => Promise<void>;
  editable: boolean; uploading: boolean; setUploading: (value: boolean) => void;
  inspect: Doc | null; setInspect: (doc: Doc | null) => void; onDemo: () => void;
  demoBusy: boolean; maxFileMb?: number;
}) {
  const [filter, setFilter] = useState("");
  const [replacement, setReplacement] = useState<Doc | null>(null);
  const [notice, setNotice] = useState("");
  const filtered = docs.filter((item) => [item.title, item.filename, item.category].some(
    (value) => value.toLocaleLowerCase().includes(filter.trim().toLocaleLowerCase())));
  const current = docs.find((item) => item.id === inspect?.id) ?? inspect;

  return <section className="section-page">
    <header className="page-heading">
      <div><div className="eyebrow"><Archive size={14} /> Documentación</div><h1>Biblioteca</h1>
        <p>Organizá los archivos que respaldan las respuestas de este espacio.</p></div>
      {editable && <button className="button primary" onClick={() => { setReplacement(null); setUploading(true); }}>
        <Plus size={18} /> Agregar documento</button>}
    </header>
    {notice && <div className="success-note" role="status">{notice}<button className="icon-button" aria-label="Cerrar aviso"
      onClick={() => setNotice("")}><X size={17} /></button></div>}
    {loading ? <div className="loading" role="status"><LoaderCircle size={19} className="spin" /> Abriendo biblioteca…</div> : !docs.length
      ? <Empty title="Todavía no hay documentos">
        <p>Los PDF, TXT y Markdown aparecen acá a medida que se procesan.</p>
        {editable && <button className="button" onClick={onDemo} disabled={demoBusy}>{demoBusy ? "Agregando…" : "Cargar ejemplos"}</button>}
      </Empty>
      : <div className="table-card">
        <div className="table-tools"><span><strong>{docs.length}</strong> {docs.length === 1 ? "documento" : "documentos"}</span>
          <label className="search-field"><Search size={17} /><span className="sr-only">Filtrar documentos</span>
            <input placeholder="Filtrar documentos" value={filter} onChange={(event) => setFilter(event.target.value)} /></label>
        </div>
        {filtered.length ? <ul className="document-list">
          {filtered.map((item) => <li key={item.id}>
            <button className="document-row" onClick={() => setInspect(item)}>
              <FileTile ext={item.filename} />
              <span className="document-name"><strong>{item.title}</strong><small>{item.category} · v{item.ordinal}</small></span>
              <span className="row-date">{dateLabel(item.created)}</span>
              <Status value={["queued", "running"].includes(item.job_status) ?
                (item.status === "ready" ? item.job_status : item.status) : item.status} />
              <ChevronRight size={16} className="chevron" />
            </button>
          </li>)}
        </ul> : <p className="no-results">No hay documentos que coincidan con «{filter}».</p>}
      </div>}
    {current && !uploading && <DocumentDetails key={current.id} doc={current} canEdit={editable}
      canRetire={workspace.role === "admin"} onClose={() => setInspect(null)}
      onReplace={() => { setReplacement(current); setUploading(true); }}
      onChange={refresh} onRetired={() => { setInspect(null); setNotice("Documento retirado de la biblioteca."); }} />}
    {uploading && <Upload workspace={workspace} replacement={replacement} maxFileMb={maxFileMb ?? 20}
      close={() => { setUploading(false); setReplacement(null); }}
      done={async (duplicate) => {
        setUploading(false); setReplacement(null); setInspect(null);
        setNotice(duplicate ? "Ese archivo ya está registrado en la biblioteca." : "Documento recibido. El procesamiento continúa en segundo plano.");
        await refresh();
      }} />}
  </section>;
}

function Upload({ workspace, replacement, maxFileMb, close, done }: {
  workspace: Workspace; replacement: Doc | null; maxFileMb: number; close: () => void;
  done: (duplicate: boolean) => Promise<void>;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [drag, setDrag] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState("");
  function select(item: File | undefined) {
    setFile(null); setFailure("");
    if (!item) return;
    if (!/\.(pdf|md|txt)$/i.test(item.name)) setFailure("Seleccioná un archivo PDF, TXT o Markdown.");
    else if (!item.size || item.size > maxFileMb * 1024 * 1024) setFailure(`Elegí un archivo entre 1 byte y ${maxFileMb} MB.`);
    else setFile(item);
  }
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file) return;
    const data = new FormData(event.currentTarget);
    data.set("file", file);
    data.set("workspace_id", workspace.id);
    if (replacement) data.set("document_id", replacement.id);
    setBusy(true); setFailure("");
    try { await done((await api<{ duplicate: boolean }>("/documents", { method: "POST", body: data })).duplicate); }
    catch (error) { setFailure(messageOf(error)); }
    finally { setBusy(false); }
  }
  return <Modal title={replacement ? "Subir una nueva versión" : "Agregar documento"} onClose={close}>
    <form className="form-stack" onSubmit={submit}>
      <label className={`drop-area ${drag ? "drag-active" : ""}`} onDragOver={(event) => { event.preventDefault(); setDrag(true); }}
        onDragLeave={() => setDrag(false)} onDrop={(event) => {
          event.preventDefault(); setDrag(false); select(event.dataTransfer.files[0]);
        }}>
        <input type="file" accept=".pdf,.txt,.md" onChange={(event) => { select(event.target.files?.[0]); event.target.value = ""; }} />
        <UploadCloud size={25} /><strong>{file ? file.name : "Elegí o arrastrá un archivo"}</strong>
        <span>PDF, TXT o Markdown · hasta {maxFileMb} MB</span>
      </label>
      {!replacement && <><label>Título<input name="title" placeholder="Opcional, se usa el nombre del archivo" maxLength={120} /></label>
        <label>Categoría<input name="category" placeholder="General" maxLength={40} /></label></>}
      {replacement && <p className="form-note">La versión vigente de «{replacement.title}» seguirá disponible durante el procesamiento.</p>}
      {failure && <ErrorNote>{failure}</ErrorNote>}
      <button className="button primary" disabled={!file || busy}>{busy ? "Subiendo…" : "Subir documento"}<ArrowRight size={17} /></button>
    </form>
  </Modal>;
}

function DocumentDetails({ doc, canEdit, canRetire, onClose, onReplace, onChange, onRetired }: {
  doc: Doc; canEdit: boolean; canRetire: boolean; onClose: () => void; onReplace: () => void;
  onChange: () => Promise<void>; onRetired: () => void;
}) {
  const [versions, setVersions] = useState<Version[]>([]);
  const [failure, setFailure] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [loading, setLoading] = useState(true);
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    const ctrl = new AbortController();
    api<Version[]>(`/documents/${doc.id}/versions`, { signal: ctrl.signal }).then(setVersions)
      .catch((error) => { if (!ctrl.signal.aborted) setFailure(messageOf(error)); })
      .finally(() => { if (!ctrl.signal.aborted) setLoading(false); });
    return () => ctrl.abort();
  }, [doc.id, doc.status, doc.job_status, refresh]);
  async function action(version: Version, name: string) {
    setBusy(true); setFailure("");
    try {
      await api(`/versions/${version.id}/${name}`, json("POST"));
      await onChange(); setRefresh((v) => v + 1);
    } catch (error) { setFailure(messageOf(error)); }
    finally { setBusy(false); }
  }
  async function retire() {
    setBusy(true); setFailure("");
    try { await api(`/documents/${doc.id}`, json("DELETE")); await onChange(); onRetired(); }
    catch (error) { setFailure(messageOf(error)); }
    finally { setBusy(false); }
  }
  return <Modal title={doc.title} onClose={onClose}>
    <div className="detail-meta"><FileTile ext={doc.filename} /><div><strong>{doc.filename}</strong><span>{doc.category}</span></div></div>
    <div className="section-heading"><h3>Versiones</h3>{canEdit && <button className="button small" onClick={onReplace}><Plus size={15} /> Nueva versión</button>}</div>
    {loading && <p className="loading" role="status"><LoaderCircle size={18} className="spin" /> Cargando versiones…</p>}
    <ul className="version-list">{versions.map((version) => {
      const queued = ["queued", "running"].includes(version.job_status);
      const active = doc.active_version_id === version.id;
      return <li key={version.id}>
        <div className="version-head"><strong>Versión {version.ordinal}{active ? " · Vigente" : ""}</strong>
          <Status value={queued && version.status === "ready" ? version.job_status : version.status} /></div>
        <small>{dateLabel(version.created)}{version.page_count > 0 && ` · ${version.page_count} pág.`}</small>
        {version.error && <p className="error-inline">{errorLabel(version.error)}</p>}
        <div className="version-actions">
          {active && <a className="button small" href={`/v1/versions/${version.id}/file`} download><ArrowDownToLine size={15} /> Archivo</a>}
          {canEdit && queued && <button className="button small" disabled={busy} onClick={() => action(version, "cancel")}><Square size={14} /> Cancelar</button>}
          {canEdit && !queued && ["cancelled", "failed"].includes(version.job_status) && version.status !== "retired"
            && <button className="button small" disabled={busy} onClick={() => action(version, "retry")}><RefreshCw size={15} /> Reintentar</button>}
          {canEdit && active && !queued && <button className="button small" disabled={busy} onClick={() => action(version, "reindex")}><RefreshCw size={15} /> Reindexar</button>}
        </div>
      </li>;
    })}</ul>
    {failure && <ErrorNote>{failure}</ErrorNote>}
    {canRetire && (confirm ? <div className="confirm-box"><p>Se eliminarán sus archivos e índices activos y se retirarán las respuestas derivadas.</p>
      <div className="modal-actions"><button className="button small" onClick={() => setConfirm(false)}>Volver</button>
        <button className="button danger small" disabled={busy} onClick={retire}>Confirmar retiro</button></div>
    </div> : <button className="button small danger-text" onClick={() => setConfirm(true)}><Trash2 size={15} /> Retirar documento</button>)}
  </Modal>;
}

export function SearchView({ workspace, onSource }: { workspace: Workspace; onSource: (value: Source) => void }) {
  type SearchMode = NonNullable<ApiBody<"SearchInput">["mode"]>;
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState<SearchMode>("hybrid");
  const [result, setResult] = useState<Source[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError(""); setResult(null);
    try { setResult(await api<Source[]>("/search", json<ApiBody<"SearchInput">>(
      "POST", { workspace_id: workspace.id, query, mode }
    ))); }
    catch (error) { setError(messageOf(error)); }
    finally { setBusy(false); }
  }
  return <section className="section-page">
    <header className="page-heading"><div><div className="eyebrow"><Search size={14} /> Recuperación</div>
      <h1>Búsqueda documental</h1><p>Localizá páginas y fragmentos en las versiones vigentes.</p></div></header>
    <form className="search-form" onSubmit={submit}>
      <label className="search-field"><Search size={19} /><span className="sr-only">Términos de búsqueda</span>
        <input value={query} onChange={(event) => setQuery(event.target.value)} maxLength={900} minLength={2} required placeholder="Buscá un tema, procedimiento o término…" /></label>
      <label><span className="sr-only">Modo de búsqueda</span><select value={mode} onChange={(event) => setMode(event.target.value as SearchMode)}>
        <option value="hybrid">Híbrida</option><option value="lexical">Texto</option><option value="vector">Vectorial</option>
      </select></label>
      <button className="button primary" disabled={busy}>{busy ? "Buscando…" : "Buscar"}</button>
    </form>
    {error && <ErrorNote>{error}</ErrorNote>}
    {busy && <div className="loading" role="status"><LoaderCircle size={18} className="spin" /> Consultando el índice…</div>}
    {result?.length === 0 && <Empty title="Sin coincidencias"><p>Probá con otra palabra o una consulta más específica.</p></Empty>}
    {result && result.length > 0 && <div className="search-results" aria-label="Resultados">
      <h2>{result.length} {result.length === 1 ? "resultado" : "resultados"}</h2>
      {result.map((source) => <button key={source.id} onClick={() => onSource(source)}>
        <FileTile ext={source.filename} /><span><strong>{source.title}</strong><small>{source.category} · Página {source.page}</small>
          <span className="result-text">{source.text}</span></span><ChevronRight size={17} />
      </button>)}
    </div>}
  </section>;
}

export function SourcePanel({ source, docs, selected, onClose, onLibrary }: {
  source: Source | null; docs: Doc[]; selected: boolean; onClose: () => void; onLibrary: (doc?: Doc) => void;
}) {
  const [page, setPage] = useState<PageText | null>(null);
  const [number, setNumber] = useState(1);
  const [error, setError] = useState("");
  const heading = useRef<HTMLHeadingElement>(null);
  const opener = useRef<HTMLElement | null>(null);
  const ready = docs.filter((item) => item.active_version_id);
  const version = source?.version_id;
  const originPage = source?.page;
  const sourceId = source?.id;

  useEffect(() => {
    if (originPage) setNumber(originPage);
    setError(""); setPage(null);
  }, [sourceId, originPage]);
  useEffect(() => {
    if (!version) return;
    const controller = new AbortController();
    setPage(null); setError("");
    api<PageText>(`/versions/${version}/pages/${number}`, { signal: controller.signal }).then(setPage)
      .catch((error) => { if (!controller.signal.aborted) setError(messageOf(error)); });
    return () => controller.abort();
  }, [version, number]);
  useEffect(() => {
    if (!selected || !sourceId) return;
    opener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    heading.current?.focus({ preventScroll: true });
    if (matchMedia("(max-width: 1080px)").matches) heading.current?.scrollIntoView({ block: "start" });
  }, [selected, sourceId]);

  const markAt = page && source && number === source.page
    ? (source.quote ? page.text.indexOf(source.quote, source.start_offset) : source.start_offset) : -1;
  const markEnd = markAt >= 0 && source ? source.quote ? markAt + source.quote.length : source.end_offset : -1;

  return <aside className={`source-panel ${source ? "source-selected" : ""}`} aria-label="Fuentes">
    <div className="source-header"><span className="source-icon"><BookOpen size={19} strokeWidth={1.8} /></span>
      <div><h2 ref={heading} tabIndex={-1}>Fuentes</h2><p>{source ? "Evidencia documental" : "Contexto del espacio"}</p></div>
      {source && <button className="icon-button" onClick={() => { onClose(); opener.current?.focus(); }} aria-label="Cerrar fuente"><X size={18} /></button>}
    </div>
    {source ? <div className="source-content">
      <div className="source-file"><FileTile ext={source.filename} /><div><strong>{source.title}</strong><small>Versión {source.ordinal} · {source.category}</small></div></div>
      <div className="page-controls">
        <button className="icon-button" disabled={number <= 1} onClick={() => setNumber(number - 1)} aria-label="Página anterior"><ChevronLeft size={18} /></button>
        <span>Página {number}{page ? ` de ${page.page_count}` : ""}</span>
        <button className="icon-button" disabled={!page || number >= page.page_count} onClick={() => setNumber(number + 1)} aria-label="Página siguiente"><ChevronRight size={18} /></button>
      </div>
      {error ? <ErrorNote>{error}</ErrorNote> : !page ? <div className="loading" role="status"><LoaderCircle size={17} className="spin" /> Abriendo página…</div>
        : <div className="page-text">{markAt >= 0 ? <>{page.text.slice(0, markAt)}<mark>{page.text.slice(markAt, markEnd)}</mark>{page.text.slice(markEnd)}</> : page.text}</div>}
      {page && <a className="button small" href={`/v1/versions/${source.version_id}/file`} download><ArrowDownToLine size={16} /> Descargar original</a>}
    </div> : <>
      <div className="source-summary">
        <div className="source-empty-icon"><FileText size={23} strokeWidth={1.6} /></div>
        <strong>Tus citas aparecen acá</strong>
        <p>Elegí una cita en la respuesta para abrir su página y leer el extracto.</p>
      </div>
      <div className="source-library"><div className="section-heading"><h3>Biblioteca del espacio</h3><span>{ready.length}</span></div>
        {ready.length ? ready.slice(0, 5).map((item) => <button key={item.id} onClick={() => onLibrary(item)}>
          <FileTile ext={item.filename} /><span><strong>{item.title}</strong><small>{item.category}</small></span><ChevronRight size={15} />
        </button>) : <p>Los documentos indexados aparecerán acá.</p>}
        <button className="library-link" onClick={() => onLibrary()}><FolderOpen size={16} /> Ver biblioteca <ArrowRight size={15} /></button>
      </div>
    </>}
  </aside>;
}
