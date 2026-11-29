import json
import time

from .access import READ, audit, require, uid
from .config import Settings
from .db import Connection
from .documents import queue_limit
from .errors import WITHDRAWN, Problem, missing
from .retrieval import get_sources


def conversation(cx: Connection, conversation_id: str, user: str):
    row = cx.one("SELECT * FROM conversations WHERE id=? AND user_id=?", (conversation_id, user))
    if not row:
        raise missing()
    require(cx, row["workspace_id"], user, READ)
    return row


def create_conversation(cx: Connection, user: str, workspace: str, title: str) -> dict:
    require(cx, workspace, user, READ)
    data = {"id": uid(), "workspace_id": workspace, "title": title, "created": time.time()}
    cx.execute("INSERT INTO conversations VALUES (?,?,?,?,?)", (
        data["id"], workspace, user, title, data["created"]
    ))
    return data


def delete_conversation(cx: Connection, user: str, conversation_id: str) -> None:
    convo = conversation(cx, conversation_id, user)
    cx.execute("DELETE FROM conversations WHERE id=?", (conversation_id,))
    audit(cx, convo["workspace_id"], user, "conversation.deleted", conversation_id)


def submit(cx: Connection, settings: Settings, user: str, conversation_id: str,
           question: str, top_k: int, request_key: str) -> dict:
    convo = conversation(cx, conversation_id, user)
    workspace = convo["workspace_id"]
    if request_key:
        row = cx.one(
            "SELECT id AS job_id,message_id FROM jobs WHERE conversation_id=? AND payload=?",
            (conversation_id, json.dumps({"top_k": top_k, "request_key": request_key})),
        )
        if row:
            return dict(row)
    if cx.one("SELECT id FROM jobs WHERE conversation_id=? AND status IN ('queued','running')",
              (conversation_id,)):
        raise Problem(409, "answer_pending", "Ya hay una pregunta en curso en esta conversación.")
    queue_limit(cx, settings, workspace)
    now = time.time()
    job, message = uid(), uid()
    cx.execute("INSERT INTO messages(id,conversation_id,role,content,outcome,created) "
               "VALUES (?,?,'user',?,'question',?)",
               (message, conversation_id, question, now))
    cx.execute(
        "INSERT INTO jobs(id,workspace_id,actor,kind,conversation_id,message_id,payload,status,available,created) "
        "VALUES (?,?,?,'chat',?,?,?,'queued',?,?)",
        (job, workspace, user, conversation_id, message,
         json.dumps({"top_k": top_k, "request_key": request_key}), now, now)
    )
    if convo["title"] == "Nueva conversación":
        cx.execute("UPDATE conversations SET title=? WHERE id=?", (question[:80], conversation_id))
    audit(cx, workspace, user, "question.submitted", message)
    return {"job_id": job, "message_id": message}


def message_citations(cx: Connection, user: str, workspace: str, message_id: str) -> list[dict]:
    rows = cx.all("SELECT chunk_id,quote FROM citations WHERE message_id=? ORDER BY position", (message_id,))
    sources = get_sources(cx, workspace, user, [row["chunk_id"] for row in rows])
    return [
        {**sources[row["chunk_id"]], "quote": row["quote"]}
        for row in rows if row["chunk_id"] in sources
    ]


def messages(cx: Connection, user: str, conversation_id: str) -> list[dict]:
    convo = conversation(cx, conversation_id, user)
    result = []
    rows = cx.all(
        "SELECT * FROM (SELECT id,role,content,outcome,notice,created FROM messages WHERE conversation_id=? "
        "ORDER BY created DESC,id DESC LIMIT 100) recent ORDER BY created,id", (conversation_id,),
    )
    for row in rows:
        entry = dict(row)
        entry["citations"] = message_citations(cx, user, convo["workspace_id"], row["id"]) if (
            row["outcome"] == "grounded"
        ) else []
        if row["outcome"] == "grounded" and not entry["citations"]:
            entry.update(content=WITHDRAWN, outcome="withdrawn", notice="")
        result.append(entry)
    return result
