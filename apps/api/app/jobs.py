import time

from .access import ADMIN, AUDIT, EDIT, READ, audit, require
from .db import Connection
from .documents import queue_limit, version
from .errors import Problem, missing

TERMINAL = frozenset({"succeeded", "failed", "cancelled"})
PUBLIC_JOB = "id,workspace_id,kind,version_id,conversation_id,result_id,status,phase,seq,attempts,error,created"


def visible_job(cx: Connection, user: str, job_id: str) -> dict:
    row = cx.one(f"SELECT {PUBLIC_JOB},actor FROM jobs WHERE id=?", (job_id,))
    if not row:
        raise missing()
    if row["kind"] == "chat" and user != row["actor"]:
        raise missing()
    allowed = AUDIT if row["kind"] == "eval" else READ
    require(cx, row["workspace_id"], user, allowed)
    data = dict(row)
    data.pop("actor")
    return data


def change_ingestion(cx: Connection, settings, user: str, version_id: str, action: str):
    ver = version(cx, version_id, user, EDIT)
    job = cx.one("SELECT id,status FROM jobs WHERE version_id=?", (version_id,))
    if not job:
        raise missing()
    if action == "cancel":
        if job["status"] not in {"queued", "running"}:
            raise Problem(409, "job_finished", "Este trabajo ya terminó.")
        cx.execute(
            "UPDATE jobs SET status='cancelled',phase='cancelled',seq=seq+1,"
            "lease_owner=NULL,lease_until=NULL WHERE id=?", (job["id"],)
        )
        cx.execute("UPDATE versions SET status='cancelled' WHERE id=? AND status!='ready'", (version_id,))
    else:
        if job["status"] in {"queued", "running"}:
            raise Problem(409, "already_queued", "La versión ya tiene un trabajo en curso.")
        if action == "retry" and job["status"] not in {"failed", "cancelled"}:
            raise Problem(409, "retry_unavailable", "Solo se reintentan trabajos fallidos o cancelados.")
        if ver["status"] == "retired" or cx.one(
            "SELECT j.id FROM jobs j JOIN versions v ON v.id=j.version_id "
            "WHERE v.document_id=? AND v.id!=? AND j.status IN ('queued','running')",
            (ver["document_id"], version_id),
        ):
            raise Problem(409, "version_unavailable", "La versión está archivada o hay otra en procesamiento.")
        active = ver["active_version_id"]
        if active and active != version_id:
            ordinal = cx.one("SELECT ordinal FROM versions WHERE id=?", (active,))["ordinal"]
            if ordinal > ver["ordinal"]:
                raise Problem(409, "version_superseded", "Ya hay una versión posterior vigente.")
        queue_limit(cx, settings, ver["workspace_id"])
        cx.execute(
            "UPDATE jobs SET status='queued',phase='queued',seq=seq+1,attempts=0,actor=?,"
            "available=?,error=NULL,lease_owner=NULL,lease_until=NULL WHERE id=?",
            (user, time.time(), job["id"]),
        )
        cx.execute(
            "UPDATE versions SET status=CASE WHEN status='ready' THEN status ELSE 'pending' END,"
            "error=NULL WHERE id=?", (version_id,),
        )
    audit(cx, ver["workspace_id"], user, "ingestion." + action, version_id)
    return visible_job(cx, user, job["id"])


def list_jobs(cx: Connection, user: str, workspace: str) -> list[dict]:
    role = require(cx, workspace, user)
    if role == "auditor":
        sql, params = "kind='eval'", ()
    elif role in ADMIN:
        sql, params = "(kind!='chat' OR actor=?)", (user,)
    else:
        sql, params = "(kind='ingest' OR (kind='chat' AND actor=?))", (user,)
    return [dict(row) for row in cx.all(
        f"SELECT {PUBLIC_JOB} FROM jobs WHERE workspace_id=? AND {sql} ORDER BY created DESC LIMIT 100",
        (workspace, *params),
    )]
