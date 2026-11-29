import hashlib
import logging
import time
from io import BytesIO
from pathlib import PurePath

from pypdf import PdfReader

from .access import ADMIN, EDIT, READ, audit, require, uid
from .config import Settings
from .db import Connection
from .errors import WITHDRAWN, Problem, ProcessingError, missing

logging.getLogger("pypdf").setLevel(logging.CRITICAL)
EXTENSIONS = {".pdf", ".txt", ".md"}
MAX_PAGES = 350
MAX_TEXT = 1_200_000
MAX_CHUNKS = 1800
DEMO_DOCUMENTS = (
    ("Manual de compras", "Operaciones", "manual-de-compras.pdf"),
    ("Guía de vacaciones", "Personas", "guia-de-vacaciones.md"),
    ("Accesos y seguridad", "Tecnología", "accesos-y-seguridad.txt"),
)


def file_type(name: str, data: bytes, size_limit: int) -> tuple[str, str]:
    name = PurePath(name.replace("\\", "/")).name
    ext = PurePath(name).suffix.lower()
    if len(name) > 180 or not name or any(ord(c) < 32 for c in name) or ext not in EXTENSIONS:
        raise Problem(422, "file_type", "Seleccioná un archivo PDF, TXT o Markdown válido.")
    if not 0 < len(data) <= size_limit:
        raise Problem(413, "file_size", "El archivo está vacío o supera el límite permitido.")
    if ext == ".pdf":
        if not data.startswith(b"%PDF-"):
            raise Problem(422, "file_signature", "El archivo seleccionado no tiene una cabecera PDF válida.")
    else:
        try:
            if "\x00" in data.decode("utf-8-sig"):
                raise UnicodeError
        except UnicodeError:
            raise Problem(422, "file_encoding", "Guardá el archivo de texto en UTF-8 y volvé a subirlo.") from None
    return name, ext


def parse_pages(filename: str, raw: bytes) -> list[str]:
    if filename.lower().endswith(".pdf"):
        try:
            reader = PdfReader(BytesIO(raw), strict=True)
            if reader.is_encrypted:
                raise ProcessingError("encrypted_pdf")
            if len(reader.pages) > MAX_PAGES:
                raise ProcessingError("page_limit")
            pages, chars = [], 0
            for page in reader.pages:
                text = page.extract_text() or ""
                chars += len(text)
                if chars > MAX_TEXT:
                    raise ProcessingError("text_limit")
                pages.append(text)
        except ProcessingError:
            raise
        except Exception:
            raise ProcessingError("invalid_pdf") from None
    else:
        pages = raw.decode("utf-8-sig").split("\f")
        if len(pages) > MAX_PAGES or sum(map(len, pages)) > MAX_TEXT:
            raise ProcessingError("text_limit")
    pages = [text.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n") for text in pages]
    if not any(page.strip() for page in pages):
        raise ProcessingError("requires_ocr" if filename.lower().endswith(".pdf") else "empty_text")
    return pages


def make_chunks(pages: list[str]):
    count = 0
    for number, page in enumerate(pages, 1):
        start = 0
        while start < len(page):
            end = min(start + 1650, len(page))
            if end < len(page):
                stop = max(page.rfind("\n", start + 1100, end), page.rfind(" ", start + 1100, end))
                if stop > start:
                    end = stop
            body = page[start:end]
            left = start + len(body) - len(body.lstrip())
            right = start + len(body.rstrip())
            if left < right:
                count += 1
                if count > MAX_CHUNKS:
                    raise ProcessingError("chunk_limit")
                yield (uid(), number, left, right, page[left:right])
            if end == len(page):
                break
            overlap = page.find(" ", end - 250, end - 100)
            start = overlap + 1 if overlap > start else end - 230


def document(cx: Connection, document_id: str, user: str, roles=READ):
    row = cx.one("SELECT * FROM documents WHERE id=? AND retired=0", (document_id,))
    if not row:
        raise missing()
    require(cx, row["workspace_id"], user, roles)
    return row


def version(cx: Connection, version_id: str, user: str, roles=READ):
    row = cx.one(
        "SELECT v.id,v.document_id,v.ordinal,v.status,v.filename,v.page_count,v.model_id,"
        "d.workspace_id,d.active_version_id,d.title FROM versions v "
        "JOIN documents d ON d.id=v.document_id WHERE v.id=? AND d.retired=0", (version_id,)
    )
    if not row:
        raise missing()
    require(cx, row["workspace_id"], user, roles)
    return row


def queue_limit(cx: Connection, settings: Settings, workspace: str) -> None:
    count = cx.one(
        "SELECT COUNT(*) AS n FROM jobs WHERE workspace_id=? AND status IN ('queued','running')",
        (workspace,),
    )["n"]
    if count >= settings.queued_limit:
        raise Problem(429, "queue_limit", "Este espacio tiene demasiados trabajos pendientes.")


def queue_upload(cx: Connection, settings: Settings, user: str, workspace: str,
                 filename: str, data: bytes, title: str, category: str, document_id: str | None = None):
    require(cx, workspace, user, EDIT)
    name, _ = file_type(filename, data, settings.file_limit)
    sha = hashlib.sha256(data).hexdigest()
    if document_id and document(cx, document_id, user, EDIT)["workspace_id"] != workspace:
        raise missing()
    existing = cx.one(
        "SELECT j.id AS job_id,v.id AS version_id,v.document_id FROM versions v "
        "JOIN documents d ON d.id=v.document_id JOIN jobs j ON j.version_id=v.id "
        "WHERE d.workspace_id=? AND d.retired=0 AND v.sha256=? "
        + ("AND d.id=? " if document_id else "") + "ORDER BY v.created DESC LIMIT 1",
        (workspace, sha, document_id) if document_id else (workspace, sha),
    )
    if existing:
        return {**dict(existing), "duplicate": True}
    if document_id and cx.one(
        "SELECT j.id FROM jobs j JOIN versions v ON v.id=j.version_id "
        "WHERE v.document_id=? AND j.status IN ('queued','running')", (document_id,),
    ):
        raise Problem(409, "ingest_in_progress", "Esperá a que termine la versión que se está procesando.")
    queue_limit(cx, settings, workspace)
    used = cx.one(
        "SELECT COALESCE(SUM(v.size_bytes),0) AS n FROM versions v "
        "JOIN documents d ON d.id=v.document_id WHERE d.workspace_id=?", (workspace,)
    )["n"]
    if used + len(data) > settings.workspace_limit:
        raise Problem(413, "storage_limit", "El espacio alcanzó su límite de archivos.")
    now = time.time()
    if not document_id:
        document_id = uid()
        cx.execute(
            "INSERT INTO documents(id,workspace_id,title,category,created) VALUES (?,?,?,?,?)",
            (document_id, workspace, title or name.rsplit(".", 1)[0], category, now),
        )
    ordinal = cx.one(
        "SELECT COALESCE(MAX(ordinal),0)+1 AS n FROM versions WHERE document_id=?", (document_id,)
    )["n"]
    version_id, job_id = uid(), uid()
    cx.execute(
        "INSERT INTO versions(id,document_id,ordinal,filename,sha256,size_bytes,original,status,created) "
        "VALUES (?,?,?,?,?,?,?,'pending',?)", (version_id, document_id, ordinal, name, sha, len(data), data, now)
    )
    cx.execute(
        "INSERT INTO jobs(id,workspace_id,actor,kind,version_id,status,available,created) "
        "VALUES (?,?,?,'ingest',?,'queued',?,?)", (job_id, workspace, user, version_id, now, now)
    )
    audit(cx, workspace, user, "document.uploaded", document_id)
    return {"job_id": job_id, "version_id": version_id, "document_id": document_id, "duplicate": False}


def invalidate_answers(cx: Connection, version_id: str) -> None:
    affected = "SELECT message_id FROM answer_sources WHERE version_id=?"
    cx.execute("UPDATE messages SET content=?,outcome='withdrawn',notice='' WHERE id IN (" + affected + ")",
               (WITHDRAWN, version_id))
    cx.execute("DELETE FROM citations WHERE message_id IN (" + affected + ")", (version_id,))
    cx.execute("DELETE FROM answer_sources WHERE message_id IN (" + affected + ")", (version_id,))


def retire(cx: Connection, user: str, document_id: str) -> None:
    row = document(cx, document_id, user, ADMIN)
    for item in cx.all("SELECT id FROM versions WHERE document_id=?", (document_id,)):
        invalidate_answers(cx, item["id"])
    cx.execute("UPDATE documents SET retired=1,active_version_id=NULL,title='',category='' WHERE id=?", (document_id,))
    cx.execute("DELETE FROM versions WHERE document_id=?", (document_id,))
    audit(cx, row["workspace_id"], user, "document.retired", document_id)
