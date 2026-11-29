"use client";

import {
  ArrowRight, ArrowUp, BookOpen, BriefcaseBusiness, CalendarDays, Check, FileText, Fingerprint,
  LoaderCircle, Paperclip, ScanLine, ShieldCheck, Sparkles, TriangleAlert,
} from "lucide-react";
import { type FormEvent, type KeyboardEvent, type ReactNode, useEffect, useRef, useState } from "react";
import {
  api, type ApiBody, type Conversation, type Doc, errorLabel, type Job, json, messageOf,
  type Message, pending, type Runtime, type Source, statusName, type Workspace,
} from "../lib/api";
import { Brand, ErrorNote, FileTile } from "./ui";

export function Chat({
  workspace, conversationId, setConversationId, refreshChats, docs, docsLoading,
  onSource, onUpload, editable, onDemo, demoBusy, runtime, illustration,
}: {
  workspace: Workspace; conversationId: string; setConversationId: (id: string) => void;
  refreshChats: () => Promise<void>; docs: Doc[]; docsLoading: boolean;
  onSource: (source: Source) => void; onUpload: () => void; editable: boolean;
  onDemo: () => void; demoBusy: boolean; runtime?: Runtime; illustration: ReactNode;
}) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [job, setJob] = useState<Job | null>(null);
  const [question, setQuestion] = useState("");
  const [sending, setSending] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);
  const text = useRef<HTMLTextAreaElement>(null);
  const log = useRef<HTMLDivElement>(null);
  const localConversation = useRef("");
  const sendingRef = useRef(false);
  const generation = useRef(0);
  const request = useRef<{ question: string; conversation: string; key: string } | null>(null);

  useEffect(() => {
    if (!conversationId) return;
    const controller = new AbortController();
    if (localConversation.current !== conversationId) {
      setMessages([]); setJob(null); setError(""); setLoading(true); setQuestion("");
      localConversation.current = conversationId;
      generation.current += 1;
    }
    api<{ messages: Message[]; job: Job | null }>(`/conversations/${conversationId}/messages`, { signal: controller.signal })
      .then((value) => { setMessages(value.messages); setJob(value.job); })
      .catch((error) => { if (!controller.signal.aborted) setError(messageOf(error)); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [conversationId, reload]);

  const activeJob = pending(job) ? job?.id : undefined;
  useEffect(() => {
    if (!activeJob) return;
    const source = new EventSource(`/v1/jobs/${activeJob}/events`);
    let disposed = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const update = (next: Job) => {
      if (disposed) return;
      setJob(next);
      if (!pending(next)) { source.close(); setReload((value) => value + 1); }
    };
    source.onmessage = (event) => update(JSON.parse(event.data) as Job);
    source.addEventListener("access-lost", () => {
      source.close(); setJob(null); setReload((value) => value + 1);
      setError("El acceso a esta conversación cambió.");
    });
    source.onerror = () => {
      if (timer || disposed) return;
      timer = setTimeout(() => {
        timer = undefined;
        api<Job>("/jobs/" + activeJob).then(update).catch((error) => {
          if (!disposed) setError(messageOf(error));
        });
      }, 1400);
    };
    return () => { disposed = true; source.close(); if (timer) clearTimeout(timer); };
  }, [activeJob]);

  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight;
  }, [messages, activeJob]);

  const ready = docs.filter((item) => item.active_version_id);
  const hasDemo = ready.some((item) => item.filename === "manual-de-compras.pdf");
  const awaiting = sending || pending(job);

  function suggest(value: string) {
    setQuestion(value);
    text.current?.focus();
  }

  async function submit(event?: FormEvent<HTMLFormElement>) {
    event?.preventDefault();
    const value = question.trim();
    if (value.length < 2 || sendingRef.current || awaiting || loading) return;
    sendingRef.current = true; setSending(true); setError("");
    const currentGeneration = generation.current;
    try {
      let id = conversationId || localConversation.current;
      if (!id) {
        id = (await api<Conversation>("/conversations", json<ApiBody<"ConversationInput">>(
          "POST", { workspace_id: workspace.id }
        ))).id;
        localConversation.current = id;
        setConversationId(id);
      }
      if (request.current?.question !== value || request.current.conversation !== id) {
        request.current = { question: value, conversation: id, key: crypto.randomUUID() };
      }
      const accepted = await api<{ job_id: string; message_id: string }>(
        `/conversations/${id}/messages`, json<ApiBody<"QuestionInput">>(
          "POST", { question: value, request_key: request.current.key }
        )
      );
      if (generation.current !== currentGeneration) return;
      request.current = null;
      setQuestion("");
      setMessages((previous) => previous.some((message) => message.id === accepted.message_id) ? previous : [
        ...previous, { id: accepted.message_id, role: "user", content: value, outcome: "question",
          created: Date.now() / 1000, citations: [] },
      ]);
      setJob(await api<Job>("/jobs/" + accepted.job_id));
      setReload((previous) => previous + 1);
      void refreshChats();
    } catch (error) { if (generation.current === currentGeneration) setError(messageOf(error)); }
    finally { sendingRef.current = false; setSending(false); }
  }

  function enter(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault(); void submit();
    }
  }

  const suggestions = [
    { prompt: "¿Quién aprueba las compras menores?", icon: BriefcaseBusiness, title: "Aprobación de compras" },
    { prompt: "¿Con cuánta anticipación solicito vacaciones?", icon: CalendarDays, title: "Solicitud de vacaciones" },
    { prompt: "¿Cómo obtengo acceso a la red de invitados?", icon: Fingerprint, title: "Acceso de invitados" },
  ];

  return <section className="chat">
    <div className="chat-scroll" ref={log}>
      <div className="chat-inner">
        {loading && <div className="loading" role="status"><LoaderCircle size={19} className="spin" /> Abriendo conversación…</div>}
        {!loading && !messages.length && <div className="chat-home">
          <div className="hero">
            <div className="hero-copy">
              <div className="eyebrow"><ScanLine size={15} /> Consulta documental</div>
              <h1>Preguntá a tus<br className="hero-break" /> documentos<span>.</span></h1>
              <p>Encontrá respuestas en tu biblioteca y seguí cada cita hasta la página de origen.</p>
            </div>
            {illustration}
          </div>
          {hasDemo ? <section className="suggestions">
            <h2>Probá con una pregunta</h2>
            <div>{suggestions.map(({ title, prompt, icon: Icon }) => <button key={title} onClick={() => suggest(prompt)}>
              <span className="suggestion-icon"><Icon size={17} strokeWidth={1.8} /></span><span>{title}</span><ArrowRight size={14} />
            </button>)}</div>
          </section> : ready.length ? <section className="chat-context">
            <div className="section-heading"><h2>Documentos disponibles</h2><span>{ready.length}</span></div>
            <div className="context-files">{ready.slice(0, 3).map((item) => <span key={item.id}><FileTile ext={item.filename} />{item.title}</span>)}</div>
          </section> : <div className="start-card">
            <BookOpen size={22} />
            <div><strong>{docsLoading ? "Abriendo la biblioteca…" : docs.length ? "Preparando la biblioteca" : "Tu biblioteca está lista para empezar"}</strong>
              <p>{docs.length ? "Cuando termine la indexación, podrás consultar las fuentes." : "Cargá un archivo o usá los documentos de ejemplo."}</p></div>
            {editable && !docs.length && !docsLoading && <button className="button" onClick={onDemo} disabled={demoBusy}>
              {demoBusy ? "Agregando…" : "Cargar ejemplos"}</button>}
          </div>}
        </div>}
        {!loading && messages.length > 0 && <div className="message-list" aria-label="Mensajes de la conversación">
          {messages.map((message) => message.role === "user"
            ? <div key={message.id} className="message-user"><span>Tu pregunta</span><p>{message.content}</p></div>
            : <article key={message.id} className="message-answer">
              <Brand compact />
              <div><div className="message-byline"><strong>KnowledgeHub</strong>
                {message.outcome === "grounded" && <span><Check size={13} /> Con fuentes</span>}</div>
              <p>{message.content}</p>
              {message.notice && <aside className="conflict-notice" role="note" aria-label="Fuentes en conflicto">
                <TriangleAlert size={16} aria-hidden="true" /><p>{message.notice}</p>
              </aside>}
              {message.citations.length > 0 && <div className="answer-citations" aria-label="Citas">
                {message.citations.map((source, index) => <button key={source.id} onClick={() => onSource(source)}>
                  <span>{index + 1}</span><FileText size={15} />{source.title}<small>p. {source.page}</small>
                </button>)}
              </div>}</div>
            </article>)}
          {awaiting && <div className="chat-progress" role="status"><LoaderCircle size={17} className="spin" />
            {statusName[job?.phase ?? "starting"] ?? "Procesando"}…</div>}
        </div>}
        {job?.status === "failed" && <ErrorNote>{errorLabel(job.error)}</ErrorNote>}
        {error && <ErrorNote>{error}</ErrorNote>}
      </div>
    </div>
    <div className="composer-area">
      <form className="composer" onSubmit={submit}>
        <label className="sr-only" htmlFor="question">Tu pregunta</label>
        <textarea id="question" ref={text} maxLength={900} value={question} onKeyDown={enter}
          onChange={(event) => setQuestion(event.target.value)} rows={2}
          placeholder="Escribí tu pregunta sobre los documentos…" />
        <div className="composer-actions">
          {editable && <button type="button" className="attach" onClick={onUpload}><Paperclip size={17} /> <span>Agregar documento</span></button>}
          <span className="composer-spacer" />
          <span className="keyboard-hint">Enter para enviar</span>
          <button className="send" type="submit" disabled={question.trim().length < 2 || awaiting || loading} aria-label="Enviar pregunta">
            {awaiting ? <LoaderCircle size={20} className="spin" /> : <ArrowUp size={21} />}</button>
        </div>
      </form>
      <div className="composer-foot"><span><ShieldCheck size={14} /> Solo documentos de este espacio</span>
        <span><Sparkles size={13} /> {runtime?.provider === "ollama" ? "IA local" : "Respuesta extractiva"}</span></div>
    </div>
  </section>;
}
