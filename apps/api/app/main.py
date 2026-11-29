import asyncio
import json
import time
from contextlib import asynccontextmanager
from threading import Event, Thread
from typing import Annotated
from urllib.parse import quote, urlsplit
from uuid import UUID

from fastapi import Depends, FastAPI, File, Form, Query, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.staticfiles import StaticFiles

from . import conversations as chat
from . import documents as docs
from .access import (
    ADMIN,
    AUDIT,
    COOKIE,
    EDIT,
    READ,
    SESSION_SECONDS,
    actor,
    audit,
    create_workspace,
    digest,
    login,
    new_account,
    require,
    set_member,
    uid,
    username,
)
from .config import Settings
from .db import Database
from .errors import Problem, ProcessingError, missing
from .fixtures import load_demo
from .http_guard import BodyLimit, HttpGuard, error_response
from .jobs import TERMINAL, change_ingestion, list_jobs, visible_job
from .providers import Provider, make_provider
from .retrieval import search
from .schemas import (
    ConversationInput,
    Credentials,
    EvalInput,
    MembershipChange,
    MembershipInput,
    QuestionInput,
    SearchInput,
    WorkspaceInput,
)
from .worker import Worker


def create_app(settings: Settings | None = None, provider: Provider | None = None) -> FastAPI:
    settings = settings or Settings()
    provider = provider or make_provider(settings)
    db = Database(settings)
    worker = Worker(db, provider)

    @asynccontextmanager
    async def lifecycle(_app):
        await run_in_threadpool(db.migrate)
        stop = Event()
        thread = Thread(target=worker.run, args=(stop,), daemon=True) if settings.inline_worker else None
        if thread:
            thread.start()
        try:
            yield
        finally:
            stop.set()
            if thread:
                await run_in_threadpool(thread.join, 5)

    app = FastAPI(title="KnowledgeHub AI", version="1.0.0", lifespan=lifecycle,
                  docs_url=None, redoc_url=None, openapi_url="/v1/openapi.json")
    app.state.db, app.state.worker = db, worker
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[
        urlsplit(settings.origin).hostname, "127.0.0.1", "localhost"
    ])
    app.add_middleware(HttpGuard, origin=settings.origin, upload_limit=settings.file_limit)

    @app.exception_handler(Problem)
    def problem(request: Request, exc: Problem):
        return error_response(exc.status, exc.code, exc.message, request.state.request_id)

    @app.exception_handler(ProcessingError)
    def processing_problem(request: Request, exc: ProcessingError):
        return error_response(503, exc.code, "El proveedor local no pudo completar la operación.",
                              request.state.request_id)

    @app.exception_handler(BodyLimit)
    def size_problem(request: Request, _exc: BodyLimit):
        return error_response(413, "file_size", "La solicitud supera el límite permitido.", request.state.request_id)

    @app.exception_handler(RequestValidationError)
    def bad_input(request: Request, exc: RequestValidationError):
        fields = [{"field": ".".join(map(str, item["loc"])), "type": item["type"]} for item in exc.errors()]
        return error_response(422, "invalid_input", "Revisá los campos ingresados.", request.state.request_id, fields)

    @app.exception_handler(HTTPException)
    def http_error(request: Request, exc: HTTPException):
        friendly = {404: "No se encontró el recurso solicitado.", 405: "Método no permitido."}
        return error_response(exc.status_code, "http_error", friendly.get(exc.status_code, "Solicitud inválida."),
                              request.state.request_id)

    def current(request: Request) -> str:
        return request.cookies.get(COOKIE, "")

    Token = Annotated[str, Depends(current)]

    @app.get("/health")
    def health():
        with db.tx() as cx:
            cx.one("SELECT 1 AS healthy")
        return {"status": "ok", "database": "postgresql" if db.postgres else "sqlite"}

    @app.get("/v1/system")
    def system(token: Token):
        with db.tx() as cx:
            actor(cx, token)
        return {**provider.health(), "max_file_mb": settings.file_limit // 1024**2}

    @app.post("/v1/auth/login")
    def sign_in(body: Credentials, response: Response, token: Token):
        issued = login(db, body.username, body.password)
        with db.tx(write=True) as cx:
            if len(token) == 43:
                cx.execute("DELETE FROM sessions WHERE token_hash=?", (digest(token),))
            who = actor(cx, issued)
        response.set_cookie(COOKIE, issued, httponly=True, secure=settings.origin.startswith("https://"),
                            samesite="strict", max_age=SESSION_SECONDS, path="/")
        return who

    @app.post("/v1/auth/logout", status_code=204)
    def sign_out(token: Token):
        with db.tx(write=True) as cx:
            cx.execute("DELETE FROM sessions WHERE token_hash=?", (digest(token),))
        response = Response(status_code=204)
        response.delete_cookie(COOKIE, path="/", httponly=True, samesite="strict",
                               secure=settings.origin.startswith("https://"))
        return response

    @app.get("/v1/auth/me")
    def me(token: Token):
        with db.tx() as cx:
            return actor(cx, token)

    @app.get("/v1/workspaces")
    def workspaces(token: Token):
        with db.tx() as cx:
            user = actor(cx, token)["id"]
            return [dict(row) for row in cx.all(
                "SELECT w.*,m.role FROM workspaces w JOIN memberships m ON m.workspace_id=w.id "
                "WHERE m.user_id=? ORDER BY w.created", (user,)
            )]

    @app.post("/v1/workspaces", status_code=201)
    def add_workspace(body: WorkspaceInput, token: Token):
        with db.tx(write=True) as cx:
            who = actor(cx, token)
            if not who["operator"]:
                raise Problem(403, "operator_required", "La cuenta inicial administra la creación de espacios.")
            return create_workspace(cx, who["id"], body.name)

    @app.get("/v1/workspaces/{workspace_id}/members")
    def members(workspace_id: UUID, token: Token):
        workspace = str(workspace_id)
        with db.tx() as cx:
            require(cx, workspace, actor(cx, token)["id"], ADMIN)
            return [dict(row) for row in cx.all(
                "SELECT u.id,u.username,m.role FROM memberships m JOIN users u ON u.id=m.user_id "
                "WHERE m.workspace_id=? ORDER BY u.username", (workspace,)
            )]

    @app.post("/v1/workspaces/{workspace_id}/members", status_code=201)
    def add_member(workspace_id: UUID, body: MembershipInput, token: Token):
        workspace = str(workspace_id)
        with db.tx(write=True) as cx:
            user = actor(cx, token)["id"]
            require(cx, workspace, user, ADMIN)
            name = username(body.username)
            target = cx.one("SELECT id,username FROM users WHERE username=?", (name,))
            if body.password:
                target = new_account(cx, name, body.password)
            elif not target:
                raise Problem(404, "account_missing", "La cuenta no existe. Ingresá una contraseña para crearla.")
            set_member(cx, workspace, user, target["id"], body.role)
            return {"id": target["id"], "username": name, "role": body.role}

    @app.patch("/v1/workspaces/{workspace_id}/members/{user_id}", status_code=204)
    def update_member(workspace_id: UUID, user_id: UUID, body: MembershipChange, token: Token):
        with db.tx(write=True) as cx:
            user = actor(cx, token)["id"]
            require(cx, str(workspace_id), user, ADMIN)
            if not cx.one("SELECT 1 AS n FROM memberships WHERE workspace_id=? AND user_id=?",
                          (str(workspace_id), str(user_id))):
                raise missing()
            set_member(cx, str(workspace_id), user, str(user_id), body.role)
        return Response(status_code=204)

    @app.delete("/v1/workspaces/{workspace_id}/members/{user_id}", status_code=204)
    def remove_member(workspace_id: UUID, user_id: UUID, token: Token):
        with db.tx(write=True) as cx:
            set_member(cx, str(workspace_id), actor(cx, token)["id"], str(user_id), None)
        return Response(status_code=204)

    @app.get("/v1/workspaces/{workspace_id}/audit")
    def audit_events(workspace_id: UUID, token: Token, offset: int = Query(0, ge=0, le=100000)):
        workspace = str(workspace_id)
        with db.tx() as cx:
            require(cx, workspace, actor(cx, token)["id"], AUDIT)
            return [dict(row) for row in cx.all(
                "SELECT a.id,a.created,a.action,a.object_id,u.username FROM audit a "
                "JOIN users u ON u.id=a.actor WHERE a.workspace_id=? ORDER BY a.created DESC,a.id LIMIT 100 OFFSET ?",
                (workspace, offset),
            )]

    @app.get("/v1/workspaces/{workspace_id}/documents")
    def library(workspace_id: UUID, token: Token, offset: int = Query(0, ge=0, le=100000)):
        workspace = str(workspace_id)
        with db.tx() as cx:
            require(cx, workspace, actor(cx, token)["id"], READ)
            return [dict(row) for row in cx.all(
                "SELECT d.id,d.title,d.category,d.created,d.active_version_id,v.id AS version_id,"
                "v.ordinal,v.status,v.error,v.filename,v.model_id,v.page_count,j.id AS job_id,j.status AS job_status "
                "FROM documents d JOIN versions v ON v.document_id=d.id "
                "AND v.ordinal=(SELECT MAX(last.ordinal) FROM versions last WHERE last.document_id=d.id) "
                "JOIN jobs j ON j.version_id=v.id WHERE d.workspace_id=? AND d.retired=0 "
                "ORDER BY d.created DESC,d.id LIMIT 100 OFFSET ?", (workspace, offset),
            )]

    @app.post("/v1/documents", status_code=202)
    def upload(token: Token, workspace_id: Annotated[UUID, Form()], file: Annotated[UploadFile, File()],
               title: Annotated[str, Form(max_length=120)] = "",
               category: Annotated[str, Form(max_length=40)] = "General",
               document_id: Annotated[UUID | None, Form()] = None):
        workspace = str(workspace_id)
        with db.tx() as cx:
            require(cx, workspace, actor(cx, token)["id"], EDIT)
        data = file.file.read(settings.file_limit + 1)
        with db.tx(write=True) as cx:
            return docs.queue_upload(cx, settings, actor(cx, token)["id"], workspace, file.filename or "",
                                     data, title.strip(), category.strip() or "General",
                                     str(document_id) if document_id else None)

    @app.post("/v1/workspaces/{workspace_id}/demo", status_code=202)
    def demo(workspace_id: UUID, token: Token):
        with db.tx(write=True) as cx:
            return load_demo(cx, settings, actor(cx, token)["id"], str(workspace_id))

    @app.get("/v1/documents/{document_id}/versions")
    def versions(document_id: UUID, token: Token, offset: int = Query(0, ge=0, le=100000)):
        doc_id = str(document_id)
        with db.tx() as cx:
            docs.document(cx, doc_id, actor(cx, token)["id"])
            return [dict(row) for row in cx.all(
                "SELECT v.id,v.ordinal,v.status,v.filename,v.page_count,v.model_id,v.error,v.created,"
                "j.id AS job_id,j.status AS job_status FROM versions v JOIN jobs j ON j.version_id=v.id "
                "WHERE v.document_id=? ORDER BY v.ordinal DESC LIMIT 100 OFFSET ?", (doc_id, offset),
            )]

    @app.delete("/v1/documents/{document_id}", status_code=204)
    def retire(document_id: UUID, token: Token):
        with db.tx(write=True) as cx:
            docs.retire(cx, actor(cx, token)["id"], str(document_id))
        return Response(status_code=204)

    @app.get("/v1/versions/{version_id}/pages/{page}")
    def source_page(version_id: UUID, page: int, token: Token):
        vid = str(version_id)
        with db.tx() as cx:
            version = docs.version(cx, vid, actor(cx, token)["id"])
            record = cx.one("SELECT text FROM pages WHERE version_id=? AND page=?", (vid, page))
            if version["active_version_id"] != vid or not record:
                raise missing()
            return {**dict(version), "page": page, "text": record["text"]}

    @app.get("/v1/versions/{version_id}/file")
    def original(version_id: UUID, token: Token):
        vid = str(version_id)
        with db.tx() as cx:
            version = docs.version(cx, vid, actor(cx, token)["id"])
            if version["active_version_id"] != vid:
                raise missing()
            row = cx.one("SELECT original,filename FROM versions WHERE id=?", (vid,))
            data = bytes(row["original"])
        return Response(data, media_type="application/octet-stream",
                        headers={"Content-Disposition": "attachment; filename*=UTF-8''" + quote(row["filename"])})

    @app.post("/v1/versions/{version_id}/{action}", status_code=202)
    def ingestion_action(version_id: UUID, action: str, token: Token):
        if action not in {"cancel", "retry", "reindex"}:
            raise missing()
        with db.tx(write=True) as cx:
            return change_ingestion(cx, settings, actor(cx, token)["id"], str(version_id), action)

    @app.post("/v1/search")
    def find(body: SearchInput, token: Token):
        workspace = str(body.workspace_id)
        with db.tx() as cx:
            user = actor(cx, token)["id"]
            require(cx, workspace, user, READ)
        model, vector = "", None
        if body.mode != "lexical":
            model = provider.embedding_id()
            vector = provider.embed([body.query], query=True)[0]
        with db.tx() as cx:
            require(cx, workspace, actor(cx, token)["id"], READ)
            return search(cx, workspace, user, body.query, model, vector, body.top_k, body.mode)

    @app.get("/v1/workspaces/{workspace_id}/conversations")
    def conversation_list(workspace_id: UUID, token: Token, offset: int = Query(0, ge=0, le=100000)):
        workspace = str(workspace_id)
        with db.tx() as cx:
            user = actor(cx, token)["id"]
            require(cx, workspace, user, READ)
            return [dict(row) for row in cx.all(
                "SELECT id,title,created FROM conversations WHERE workspace_id=? AND user_id=? "
                "ORDER BY created DESC,id LIMIT 100 OFFSET ?", (workspace, user, offset)
            )]

    @app.post("/v1/conversations", status_code=201)
    def new_conversation(body: ConversationInput, token: Token):
        with db.tx(write=True) as cx:
            return chat.create_conversation(cx, actor(cx, token)["id"], str(body.workspace_id), body.title)

    @app.delete("/v1/conversations/{conversation_id}", status_code=204)
    def remove_conversation(conversation_id: UUID, token: Token):
        with db.tx(write=True) as cx:
            chat.delete_conversation(cx, actor(cx, token)["id"], str(conversation_id))
        return Response(status_code=204)

    @app.get("/v1/conversations/{conversation_id}/messages")
    def get_messages(conversation_id: UUID, token: Token):
        with db.tx() as cx:
            user = actor(cx, token)["id"]
            cid = str(conversation_id)
            messages = chat.messages(cx, user, cid)
            latest = cx.one("SELECT id FROM jobs WHERE conversation_id=? ORDER BY created DESC,id LIMIT 1", (cid,))
            return {"messages": messages, "job": visible_job(cx, user, latest["id"]) if latest else None}

    @app.post("/v1/conversations/{conversation_id}/messages", status_code=202)
    def ask(conversation_id: UUID, body: QuestionInput, token: Token):
        with db.tx(write=True) as cx:
            return chat.submit(cx, settings, actor(cx, token)["id"], str(conversation_id),
                               body.question, body.top_k, str(body.request_key or ""))

    @app.get("/v1/messages/{message_id}/citations")
    def citations(message_id: UUID, token: Token):
        mid = str(message_id)
        with db.tx() as cx:
            user = actor(cx, token)["id"]
            row = cx.one("SELECT conversation_id FROM messages WHERE id=?", (mid,))
            if not row:
                raise missing()
            conversation = chat.conversation(cx, row["conversation_id"], user)
            return chat.message_citations(cx, user, conversation["workspace_id"], mid)

    @app.get("/v1/jobs/{job_id}")
    def job_status(job_id: UUID, token: Token):
        with db.tx() as cx:
            return visible_job(cx, actor(cx, token)["id"], str(job_id))

    @app.get("/v1/workspaces/{workspace_id}/jobs")
    def workspace_jobs(workspace_id: UUID, token: Token):
        with db.tx() as cx:
            return list_jobs(cx, actor(cx, token)["id"], str(workspace_id))

    @app.get("/v1/jobs/{job_id}/events")
    async def events(job_id: UUID, request: Request, token: Token):
        jid = str(job_id)

        def snapshot():
            with db.tx() as cx:
                return visible_job(cx, actor(cx, token)["id"], jid)

        initial = await run_in_threadpool(snapshot)

        async def stream():
            current_job = initial
            last = 0
            for tick in range(120):
                if await request.is_disconnected():
                    break
                if current_job["seq"] != last:
                    last = current_job["seq"]
                    yield f"id: {last}\ndata: {json.dumps(current_job)}\n\n"
                if current_job["status"] in TERMINAL:
                    break
                if tick and tick % 15 == 0:
                    yield ": heartbeat\n\n"
                await asyncio.sleep(0.7)
                try:
                    current_job = await run_in_threadpool(snapshot)
                except Problem:
                    yield "event: access-lost\ndata: {}\n\n"
                    break

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"X-Accel-Buffering": "no"})

    @app.post("/v1/eval-runs", status_code=202)
    def enqueue_eval(body: EvalInput, token: Token):
        workspace = str(body.workspace_id)
        with db.tx(write=True) as cx:
            who = actor(cx, token)["id"]
            require(cx, workspace, who, AUDIT)
            docs.queue_limit(cx, settings, workspace)
            if cx.one("SELECT id FROM jobs WHERE workspace_id=? AND kind='eval' AND status IN ('queued','running')",
                      (workspace,)):
                raise Problem(409, "eval_pending", "Ya hay una evaluación en curso.")
            zid, now = uid(), time.time()
            cx.execute(
                "INSERT INTO jobs(id,workspace_id,actor,kind,payload,status,created,available) "
                "VALUES (?,?,?,'eval',?,'queued',?,?)",
                (zid, workspace, who, '{"full":true}' if body.full else '{"full":false}', now, now),
            )
            audit(cx, workspace, who, "eval.started", zid)
            return {"job_id": zid}

    @app.get("/v1/workspaces/{workspace_id}/eval-runs")
    def evaluations(workspace_id: UUID, token: Token):
        workspace = str(workspace_id)
        with db.tx() as cx:
            require(cx, workspace, actor(cx, token)["id"], AUDIT)
            rows = cx.all("SELECT id,dataset,model,report,created FROM eval_runs WHERE workspace_id=? "
                          "ORDER BY created DESC LIMIT 30", (workspace,))
        return [{**dict(row), "report": json.loads(row["report"])} for row in rows]

    @app.get("/v1/eval-runs/{run_id}/export")
    def export_eval(run_id: UUID, token: Token):
        with db.tx() as cx:
            who = actor(cx, token)["id"]
            row = cx.one("SELECT workspace_id,report FROM eval_runs WHERE id=?", (str(run_id),))
            if not row:
                raise missing()
            require(cx, row["workspace_id"], who, AUDIT)
        return Response(row["report"], media_type="application/json",
                        headers={"Content-Disposition": 'attachment; filename="knowledgehub-evaluation.json"'})

    if settings.web_dir.is_dir():
        app.mount("/", GZipMiddleware(StaticFiles(directory=settings.web_dir, html=True)), name="web")
    else:
        @app.get("/")
        def unbuilt():
            return Response("Build apps/web with npm run build, then restart the API.", status_code=503)
    return app


def native_app() -> FastAPI:
    from dataclasses import replace

    return create_app(replace(Settings(), inline_worker=True))
