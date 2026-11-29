"use client";

import {
  Archive, ArrowRight, BarChart3, BookOpen, Check, ChevronDown, ChevronRight, ChevronsUpDown,
  CircleHelp, Database, FileText, History, LayoutGrid, LoaderCircle, LockKeyhole, LogOut,
  MessageSquare, Plus, Search, Shield, Trash2, X,
} from "lucide-react";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import {
  ApiError, api, type ApiBody, type Conversation, type Doc, json, messageOf, roleName,
  type Runtime, type Source, type User, type Workspace,
} from "../lib/api";
import { Chat } from "./workspace-chat";
import { Library, SearchView, SourcePanel } from "./workspace-library";
import { Administration, Evaluation } from "./workspace-admin";
import { Brand, Empty, ErrorNote, Modal } from "./ui";

type View = "chat" | "library" | "search" | "evaluation" | "admin";
const views = [
  { id: "chat", label: "Asistente", icon: MessageSquare },
  { id: "library", label: "Biblioteca", icon: Archive },
  { id: "search", label: "Búsqueda", icon: Search },
  { id: "evaluation", label: "Evaluaciones", icon: BarChart3 },
  { id: "admin", label: "Administración", icon: Shield },
] as const;

function Folio({ dark = false }: { dark?: boolean }) {
  return <div className={`folio ${dark ? "folio-dark" : ""}`} aria-hidden="true">
    <div className="folio-grid" /><div className="folio-orbit" />
    <div className="folio-paper folio-back" /><div className="folio-paper folio-middle" />
    <div className="folio-paper folio-front"><span /><span /><span /><i /></div>
    <div className="folio-seal"><Search size={23} strokeWidth={1.7} /></div>
    <div className="folio-coordinate coord-one">+</div><div className="folio-coordinate coord-two">+</div>
  </div>;
}

function SignIn({ onLogin }: { onLogin: (user: User) => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    setBusy(true); setError("");
    try {
      onLogin(await api<User>("/auth/login", json<ApiBody<"Credentials">>("POST", {
        username: String(data.get("username") ?? ""), password: String(data.get("password") ?? ""),
      })));
    } catch (error) { setError(messageOf(error)); }
    finally { setBusy(false); }
  }
  return <main className="sign-in">
    <section className="sign-form">
      <Brand />
      <div className="sign-content">
        <div className="eyebrow"><LockKeyhole size={14} /> Acceso local</div>
        <h1>Entrá a tu archivo.</h1>
        <p>Iniciá sesión para consultar la biblioteca de tu espacio.</p>
        <form onSubmit={submit} className="form-stack">
          <label>Usuario<input name="username" autoComplete="username" required maxLength={40} placeholder="Tu usuario" /></label>
          <label>Contraseña<input name="password" type="password" autoComplete="current-password" required maxLength={128} placeholder="Tu contraseña" /></label>
          {error && <ErrorNote>{error}</ErrorNote>}
          <button className="button primary" disabled={busy}>{busy ? "Ingresando…" : "Iniciar sesión"}<ArrowRight size={17} /></button>
        </form>
      </div>
      <span className="sign-footer"><span className="online-dot" /> Procesamiento en este equipo</span>
    </section>
    <section className="sign-art" aria-hidden="true">
      <Folio dark />
      <p>Cada respuesta<br />tiene un origen.</p>
    </section>
  </main>;
}

export function KnowledgeHub() {
  const [user, setUser] = useState<User | null | undefined>(undefined);
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [workspaceId, setWorkspaceId] = useState("");
  const [runtime, setRuntime] = useState<Runtime>();
  const [problem, setProblem] = useState("");
  const [accountLoading, setAccountLoading] = useState(false);
  const [creating, setCreating] = useState(false);
  const [authVersion, setAuthVersion] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    api<User>("/auth/me", { signal: controller.signal }).then(setUser).catch((error) => {
      if (controller.signal.aborted) return;
      if (error instanceof ApiError && error.status === 401) setUser(null);
      else setProblem(messageOf(error));
    });
    return () => controller.abort();
  }, [authVersion]);

  useEffect(() => {
    if (!user) return;
    const controller = new AbortController();
    api<Workspace[]>("/workspaces", { signal: controller.signal }).then((items) => {
      setWorkspaces(items);
      const preferred = localStorage.getItem("kh-workspace");
      setWorkspaceId(items.find((item) => item.id === preferred)?.id ?? items[0]?.id ?? "");
      setAccountLoading(false);
    }).catch((error) => {
      if (!controller.signal.aborted) { setProblem(messageOf(error)); setAccountLoading(false); }
    });
    api<Runtime>("/system", { signal: controller.signal }).then(setRuntime).catch(() => {});
    return () => controller.abort();
  }, [user]);

  function choose(id: string) {
    localStorage.setItem("kh-workspace", id);
    setWorkspaceId(id);
  }

  async function logout() {
    try {
      await api("/auth/logout", json("POST"));
      setUser(null); setProblem(""); setWorkspaces([]); setWorkspaceId(""); setRuntime(undefined);
    } catch (error) { setProblem(messageOf(error)); }
  }

  const active = workspaces.find((item) => item.id === workspaceId);
  const createDialog = creating && <CreateWorkspace onClose={() => setCreating(false)}
    onCreated={(workspace) => { setWorkspaces((old) => [...old, workspace]); choose(workspace.id); setCreating(false); }} />;
  if (user === undefined) return <main className="startup">
    <Brand />{problem ? <><ErrorNote>{problem}</ErrorNote><button className="button" onClick={() => {
      setProblem(""); setAuthVersion((v) => v + 1);
    }}>Reintentar</button></> : <div role="status"><LoaderCircle className="spin" size={20} /> Abriendo KnowledgeHub…</div>}
  </main>;
  if (!user) return <SignIn onLogin={(who) => { setAccountLoading(true); setUser(who); }} />;
  if (!active) return <main className="startup">
    <Brand />
    {accountLoading ? <div role="status"><LoaderCircle className="spin" size={20} /> Abriendo espacios…</div> :
      <Empty title="Todavía no tenés un espacio">
        <p>{user.operator ? "Creá un espacio para organizar tus documentos." : "Un administrador puede agregarte a un espacio."}</p>
        {problem && <ErrorNote>{problem}</ErrorNote>}
        {Boolean(user.operator) && <button className="button primary" onClick={() => setCreating(true)}><Plus size={17} /> Crear espacio</button>}
        <button className="button" onClick={logout}><LogOut size={17} /> Cerrar sesión</button>
      </Empty>}{createDialog}
  </main>;
  return <><WorkspaceApp key={active.id} workspace={active} workspaces={workspaces}
    user={user} runtime={runtime} choose={choose} logout={logout} newWorkspace={() => setCreating(true)}
    accountError={problem} />{createDialog}</>;
}

function CreateWorkspace({ onClose, onCreated }: { onClose: () => void; onCreated: (value: Workspace) => void }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError("");
    try {
      const name = String(new FormData(event.currentTarget).get("name") ?? "");
      onCreated(await api<Workspace>("/workspaces", json<ApiBody<"WorkspaceInput">>("POST", { name })));
    } catch (error) { setError(messageOf(error)); }
    finally { setBusy(false); }
  }
  return <Modal title="Crear espacio" onClose={onClose}><form className="form-stack" onSubmit={submit}>
    <label>Nombre<input name="name" autoFocus required maxLength={120} placeholder="Ej. Operaciones" /></label>
    {error && <ErrorNote>{error}</ErrorNote>}
    <button className="button primary" disabled={busy}>{busy ? "Creando…" : "Crear espacio"}</button>
  </form></Modal>;
}

function WorkspaceApp({ workspace, workspaces, user, runtime, choose, logout, newWorkspace, accountError }: {
  workspace: Workspace; workspaces: Workspace[]; user: User; runtime?: Runtime;
  choose: (id: string) => void; logout: () => void; newWorkspace: () => void; accountError: string;
}) {
  const readable = workspace.role !== "auditor";
  const editable = workspace.role === "admin" || workspace.role === "editor";
  const canAudit = workspace.role === "admin" || workspace.role === "auditor";
  const [view, setView] = useState<View>(readable ? "chat" : "evaluation");
  const [docs, setDocs] = useState<Doc[]>([]);
  const [docsLoading, setDocsLoading] = useState(readable);
  const [problem, setProblem] = useState("");
  const [notice, setNotice] = useState("");
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [conversationId, setConversationId] = useState("");
  const [chatKey, setChatKey] = useState(0);
  const [source, setSource] = useState<Source | null>(null);
  const [focusSource, setFocusSource] = useState(false);
  const [inspectDoc, setInspectDoc] = useState<Doc | null>(null);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [switcher, setSwitcher] = useState(false);
  const [help, setHelp] = useState(false);
  const [demoBusy, setDemoBusy] = useState(false);
  const [deleteChat, setDeleteChat] = useState<Conversation | null>(null);
  const [deleteBusy, setDeleteBusy] = useState(false);

  const prefix = "/workspaces/" + workspace.id;
  const refreshDocs = useCallback(async (signal?: AbortSignal) => {
    if (!readable) return;
    try { setDocs(await api<Doc[]>(prefix + "/documents", { signal })); }
    catch (error) { if (!signal?.aborted) setProblem(messageOf(error)); }
    finally { if (!signal?.aborted) setDocsLoading(false); }
  }, [prefix, readable]);
  const refreshChats = useCallback(async (signal?: AbortSignal) => {
    if (!readable) return;
    try { setConversations(await api<Conversation[]>(prefix + "/conversations", { signal })); }
    catch (error) { if (!signal?.aborted) setProblem(messageOf(error)); }
  }, [prefix, readable]);

  useEffect(() => {
    const controller = new AbortController();
    void refreshDocs(controller.signal); void refreshChats(controller.signal);
    return () => controller.abort();
  }, [refreshDocs, refreshChats]);

  const processing = docs.some((doc) => ["queued", "running"].includes(doc.job_status));
  useEffect(() => {
    if (!processing) return;
    const controller = new AbortController();
    const timer = setInterval(() => void refreshDocs(controller.signal), 1300);
    return () => { clearInterval(timer); controller.abort(); };
  }, [processing, refreshDocs]);

  function navigate(next: View) {
    setView(next); setSource(null); setFocusSource(false); setNotice(""); setProblem("");
  }
  function newChat() {
    setConversationId(""); setChatKey((value) => value + 1); navigate("chat");
  }
  function openConversation(id: string) {
    setConversationId(id); navigate("chat");
  }
  function showSource(item: Source) {
    setSource(item); setFocusSource(true);
  }
  function showLibrary(doc?: Doc) {
    navigate("library"); setInspectDoc(doc ?? null);
  }
  function upload() {
    showLibrary(); setUploadOpen(true);
  }

  async function seedDemo() {
    setDemoBusy(true); setProblem(""); setNotice("");
    try {
      await api(prefix + "/demo", json("POST"));
      await refreshDocs();
      setNotice("Documentos de ejemplo agregados a la biblioteca.");
    } catch (error) { setProblem(messageOf(error)); }
    finally { setDemoBusy(false); }
  }

  async function removeChat() {
    if (!deleteChat) return;
    setDeleteBusy(true);
    try {
      await api("/conversations/" + deleteChat.id, json("DELETE"));
      if (conversationId === deleteChat.id) newChat();
      setDeleteChat(null);
      await refreshChats();
    } catch (error) { setProblem(messageOf(error)); setDeleteChat(null); }
    finally { setDeleteBusy(false); }
  }

  const allowedViews = views.filter((item) =>
    (readable && ["chat", "library", "search"].includes(item.id)) ||
    (canAudit && item.id === "evaluation") || (workspace.role === "admin" && item.id === "admin"));
  const activeLabel = views.find((item) => item.id === view)?.label;
  const rightVisible = view === "chat" || (view === "search" && Boolean(source));

  return <div className="app-shell">
    <a className="skip-link" href="#contenido">Saltar al contenido</a>
    <aside className="sidebar">
      <div className="sidebar-brand"><Brand /></div>
      <div className="space-wrap">
        <button className="space-select" onClick={() => setSwitcher((value) => !value)} aria-expanded={switcher}>
          <span className="space-icon"><LayoutGrid size={18} /></span>
          <span><small>ESPACIO ACTIVO</small><strong>{workspace.name}</strong></span><ChevronsUpDown size={16} className="space-chevron" />
        </button>
        {switcher && <div className="space-menu" aria-label="Espacios">
          {workspaces.map((item) => <button key={item.id} onClick={() => { choose(item.id); setSwitcher(false); }}>
            <span>{item.name}</span>{item.id === workspace.id && <Check size={17} />}</button>)}
          {Boolean(user.operator) && <button onClick={() => { setSwitcher(false); newWorkspace(); }}><Plus size={15} /> Crear espacio</button>}
        </div>}
      </div>
      {readable && <button className="new-chat" onClick={newChat}><Plus size={19} /><span>Nueva conversación</span></button>}
      <nav className="nav-list" aria-label="Principal">
        {allowedViews.map(({ id, label, icon: Icon }) => <button key={id} onClick={() => navigate(id)}
          aria-current={view === id ? "page" : undefined} className={view === id ? "nav-active" : ""}>
          <Icon size={18} strokeWidth={1.8} /><span>{label}</span></button>)}
      </nav>
      {readable && <section className="history">
        <h2><History size={15} /> Historial</h2>
        {!conversations.length && <p>Tus consultas aparecen acá.</p>}
        {conversations.map((chat) => <div className={`history-row ${chat.id === conversationId && view === "chat" ? "history-active" : ""}`} key={chat.id}>
          <button onClick={() => openConversation(chat.id)} title={chat.title}>{chat.title}</button>
          <button aria-label={`Eliminar conversación ${chat.title}`} onClick={() => setDeleteChat(chat)}>
            <Trash2 size={14} /></button>
        </div>)}
      </section>}
      <div className="sidebar-bottom">
        <button className="help-button" onClick={() => setHelp(true)}><CircleHelp size={17} /> Ayuda</button>
        <div className="profile"><span className="avatar">{user.username.slice(0, 2).toUpperCase()}</span>
          <span><strong>{user.username}</strong><small>{roleName[workspace.role]}</small></span>
          <button className="icon-button" aria-label="Cerrar sesión" onClick={logout}><LogOut size={17} /></button>
        </div>
      </div>
    </aside>
    <div className="main-shell">
      <header className="topbar">
        <div className="breadcrumbs"><BookOpen size={17} /><span>{workspace.name}</span><ChevronRight size={15} /><strong>{activeLabel}</strong></div>
        <button className="runtime" onClick={() => setHelp(true)}>
          <i className={runtime?.available ? "online-dot" : "offline-dot"} />
          <span>{runtime ? runtime.provider === "extractive" ? "Modo extractivo" : runtime.available ? "Ollama local" : "Ollama sin conexión" : "Motor local"}</span>
          <ChevronDown size={14} />
        </button>
      </header>
      {(problem || accountError || notice) && <div className="notices">
        {(problem || accountError) && <ErrorNote>{problem || accountError}</ErrorNote>}
        {notice && <div role="status" className="success-note"><Check size={17} />{notice}
          <button className="icon-button" aria-label="Cerrar aviso" onClick={() => setNotice("")}><X size={17} /></button></div>}
      </div>}
      <div className={`workspace-layout ${rightVisible ? "with-source" : ""}`}>
        <main id="contenido" className={"main-view view-" + view} tabIndex={-1}>
          {view === "chat" && <Chat key={chatKey} workspace={workspace} conversationId={conversationId}
            setConversationId={setConversationId} refreshChats={refreshChats} docs={docs}
            docsLoading={docsLoading} onSource={showSource} onUpload={upload} editable={editable}
            onDemo={seedDemo} demoBusy={demoBusy} runtime={runtime} illustration={<Folio />} />}
          {view === "library" && <Library workspace={workspace} docs={docs} loading={docsLoading}
            refresh={refreshDocs} editable={editable} uploading={uploadOpen} setUploading={setUploadOpen}
            inspect={inspectDoc} setInspect={setInspectDoc} onDemo={seedDemo} demoBusy={demoBusy}
            maxFileMb={runtime?.max_file_mb} />}
          {view === "search" && <SearchView workspace={workspace} onSource={showSource} />}
          {view === "evaluation" && <Evaluation workspace={workspace} />}
          {view === "admin" && <Administration workspace={workspace} user={user} />}
        </main>
        {rightVisible && <SourcePanel source={source} docs={docs} selected={focusSource}
          onClose={() => { setSource(null); setFocusSource(false); }}
          onLibrary={showLibrary} />}
      </div>
    </div>
    {help && <Modal title="Entorno local" onClose={() => setHelp(false)}>
      <div className="help-content"><Database size={26} /><p>Los documentos y el historial se conservan en este equipo.</p>
      <dl><div><dt>Modo</dt><dd>{runtime?.provider === "extractive" ? "Extractivo · fragmentos literales" : "Generativo · Ollama"}</dd></div>
        <div><dt>Modelo</dt><dd>{runtime?.model ?? "Sin información"}</dd></div>
        <div><dt>Archivos</dt><dd>PDF, TXT, Markdown · {runtime?.max_file_mb ?? 20} MB por archivo</dd></div>
      </dl></div>
    </Modal>}
    {deleteChat && <Modal title="Eliminar conversación" onClose={() => setDeleteChat(null)}>
      <p>Se eliminarán los mensajes y las citas de «{deleteChat.title}».</p>
      <div className="modal-actions"><button className="button" onClick={() => setDeleteChat(null)}>Cancelar</button>
      <button className="button danger" onClick={removeChat} disabled={deleteBusy}>Eliminar</button></div>
    </Modal>}
  </div>;
}
