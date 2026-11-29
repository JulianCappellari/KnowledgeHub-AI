import json
import logging
import re
import time
import unicodedata
from collections import defaultdict
from threading import Event, Thread

from .access import AUDIT, EDIT, READ, audit, require, uid
from .conflicts import DISCREPANCY, describe, find_conflicts
from .conversations import conversation, message_citations
from .db import Connection, Database
from .documents import invalidate_answers, make_chunks, parse_pages
from .errors import ABSTENTION, Problem, ProcessingError
from .providers import Answer, Provider, validated
from .retrieval import Source, by_similarity, get_sources, search, terms, vector_value

LOG = logging.getLogger("knowledgehub.worker")


REFERENCE = re.compile(
    r"^\s*¿?\s*(y|e|pero|entonces|and|what about)\b|\b(primer|segundo|tercer|ultimo|anterior|mismo|"
    r"eso|esa|ese|esto|caso|first|second|latter|former|that one|same)\b", re.I
)


class Obsolete(Exception):
    pass


def elliptical(question: str) -> bool:
    """Questions that depend on earlier turns: few content terms or explicit back-references."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", question) if not unicodedata.combining(c))
    return len(terms(question)) <= 3 or bool(REFERENCE.search(plain))


def fuse(rankings: list[list[Source]], top_k: int) -> list[Source]:
    if len(rankings) == 1:
        return rankings[0]
    scores: dict[str, float] = defaultdict(float)
    found: dict[str, Source] = {}
    for weight, ranking in zip((1.0, 0.9), rankings, strict=False):
        for rank, source in enumerate(ranking, 1):
            scores[source["id"]] += weight / (60 + rank)
            found[source["id"]] = source
    return [found[key] for key in sorted(scores, key=lambda key: (-scores[key], key))[:top_k]]


def flag_conflicts(answer: Answer, sources: list[Source]) -> Answer:
    if answer.outcome != "grounded":
        return answer
    conflicts = find_conflicts(answer.citations, sources)
    if not conflicts:
        return answer
    citations = dict(answer.citations)
    for conflict in conflicts:
        citations.setdefault(sources[conflict.other.source_index]["id"], conflict.other.text)
    notice = ""
    if not DISCREPANCY.search(answer.text) or len(citations) > len(answer.citations):
        notice = describe(conflicts, sources)
    return Answer(answer.text, answer.outcome, tuple(citations.items()), notice)


def earlier_turns(cx: Connection, user: str, workspace: str, conversation_id: str,
                  message_id: str, created: float) -> tuple[str, ...]:
    """Last two earlier questions, each with its answer only while that answer is still
    grounded and every one of its citations remains accessible to this user."""
    rows = cx.all(
        "SELECT id,role,content,outcome FROM messages WHERE conversation_id=? AND id!=? AND created<=? "
        "ORDER BY created DESC,id DESC LIMIT 4", (conversation_id, message_id, created),
    )
    turns: list[str] = []
    answer = ""
    for row in rows:
        if row["role"] == "assistant":
            answer = ""
            if row["outcome"] == "grounded":
                stored = cx.one("SELECT COUNT(*) AS n FROM citations WHERE message_id=?", (row["id"],))["n"]
                visible = message_citations(cx, user, workspace, row["id"])
                answer = row["content"] if stored and len(visible) == stored else ""
        else:
            turns.append(row["content"] + (f"\nRespuesta anterior: {answer}" if answer else ""))
            answer = ""
    return tuple(reversed(turns[:2]))


class Worker:
    def __init__(self, db: Database, provider: Provider):
        self.db = db
        self.provider = provider
        self.lease = db.settings.lease_seconds

    def claim(self):
        now = time.time()
        owner = uid()
        with self.db.tx(write=True) as cx:
            expired = cx.all("SELECT * FROM jobs WHERE status='running' AND lease_until<=?", (now,))
            for row in expired:
                self._fail(cx, row, "lease_expired", retry=row["kind"] != "eval", now=now)
            if cx.one("SELECT id FROM jobs WHERE status='running' LIMIT 1"):
                return None
            lock = " FOR UPDATE SKIP LOCKED" if cx.postgres else ""
            job = cx.one(
                "SELECT * FROM jobs WHERE status='queued' AND available<=? "
                "ORDER BY CASE WHEN kind='eval' THEN 1 ELSE 0 END,created,id LIMIT 1" + lock, (now,)
            )
            if not job:
                return None
            cx.execute(
                "UPDATE jobs SET status='running',phase='starting',seq=seq+1,attempts=attempts+1,"
                "lease_owner=?,lease_until=? WHERE id=?", (owner, now + self.lease, job["id"])
            )
            return {**dict(job), "lease_owner": owner, "attempts": job["attempts"] + 1}

    def _owned(self, cx: Connection, job: dict) -> None:
        row = cx.one("SELECT id FROM jobs WHERE id=? AND status='running' AND lease_owner=? AND lease_until>?",
                     (job["id"], job["lease_owner"], time.time()))
        if not row:
            raise Obsolete

    def _renew(self, job: dict, stop: Event) -> None:
        while not stop.wait(self.lease / 3):
            try:
                with self.db.tx(write=True) as cx:
                    self._owned(cx, job)
                    cx.execute("UPDATE jobs SET lease_until=? WHERE id=?", (time.time() + self.lease, job["id"]))
            except Obsolete:
                return
            except Exception as exc:
                LOG.warning("heartbeat_error job_id=%s type=%s", job["id"], type(exc).__name__)

    def phase(self, job: dict, name: str, version_status: str | None = None) -> None:
        with self.db.tx(write=True) as cx:
            self._owned(cx, job)
            cx.execute("UPDATE jobs SET phase=?,seq=seq+1 WHERE id=?", (name, job["id"]))
            if version_status:
                cx.execute("UPDATE versions SET status=? WHERE id=? AND status!='ready'",
                           (version_status, job["version_id"]))

    def _fail(self, cx: Connection, job, code: str, retry: bool, now: float) -> None:
        retry = retry and job["attempts"] < 3
        state = "queued" if retry else "failed"
        cx.execute(
            "UPDATE jobs SET status=?,phase=?,seq=seq+1,error=?,available=?,"
            "lease_until=NULL,lease_owner=NULL WHERE id=?",
            (state, state, code, now + (2 ** job["attempts"] if retry else 0), job["id"]),
        )
        if job["version_id"]:
            cx.execute(
                "UPDATE versions SET status=CASE WHEN status='ready' THEN status ELSE ? END,"
                "error=? WHERE id=?", ("pending" if retry else "failed", code, job["version_id"])
            )
        if not retry:
            audit(cx, job["workspace_id"], job["actor"], "job.failed", job["id"])

    def _finish(self, cx: Connection, job: dict, result: str | None = None) -> None:
        cx.execute(
            "UPDATE jobs SET status='succeeded',phase='done',seq=seq+1,result_id=?,"
            "error=NULL,lease_owner=NULL,lease_until=NULL WHERE id=?", (result, job["id"])
        )
        audit(cx, job["workspace_id"], job["actor"], job["kind"] + ".completed", job["id"])

    def ingest(self, job: dict) -> None:
        version_id = job["version_id"]
        self.phase(job, "parsing", "parsing")
        with self.db.tx() as cx:
            require(cx, job["workspace_id"], job["actor"], EDIT)
            original = cx.one(
                "SELECT v.filename,v.original,v.document_id FROM versions v JOIN documents d "
                "ON d.id=v.document_id WHERE v.id=? AND d.retired=0", (version_id,)
            )
        if not original:
            raise Obsolete
        pages = parse_pages(original["filename"], bytes(original["original"]))
        chunks = list(make_chunks(pages))
        self.phase(job, "indexing", "indexing")
        generation = self.provider.embedding_id()
        vectors = []
        for start in range(0, len(chunks), 16):
            self.phase(job, "indexing")
            vectors.extend(self.provider.embed([chunk[4] for chunk in chunks[start:start + 16]]))
        if len(vectors) != len(chunks) or not vectors or any(len(v) != len(vectors[0]) for v in vectors):
            raise ProcessingError("invalid_embedding")
        if self.provider.embedding_id() != generation:
            raise ProcessingError("embedding_changed", retryable=True)
        with self.db.tx(write=True) as cx:
            self._owned(cx, job)
            require(cx, job["workspace_id"], job["actor"], EDIT)
            doc = cx.one("SELECT active_version_id FROM documents WHERE id=? AND retired=0",
                         (original["document_id"],))
            if not doc:
                raise Obsolete
            old_id = doc["active_version_id"]
            if old_id:
                invalidate_answers(cx, old_id)
                if old_id != version_id:
                    cx.execute("UPDATE versions SET status='retired' WHERE id=?", (old_id,))
            cx.execute("DELETE FROM pages WHERE version_id=?", (version_id,))
            cx.many("INSERT INTO pages VALUES (?,?,?)", (
                (version_id, number, text) for number, text in enumerate(pages, 1)
            ))
            cx.many("INSERT INTO chunks VALUES (?,?,?,?,?,?,?)", (
                (chunk_id, version_id, page, start, end, text, " ".join(terms(text)))
                for chunk_id, page, start, end, text in chunks
            ))
            expression = "CAST(? AS vector)" if cx.postgres else "?"
            cx.many("INSERT INTO embeddings VALUES (?,?,?," + expression + ")", (
                (chunk[0], generation, len(vector), vector_value(cx, vector))
                for chunk, vector in zip(chunks, vectors, strict=True)
            ))
            cx.execute("UPDATE versions SET status='ready',error=NULL,model_id=?,page_count=? WHERE id=?",
                       (generation, len(pages), version_id))
            cx.execute("UPDATE documents SET active_version_id=? WHERE id=?", (version_id, original["document_id"]))
            self._finish(cx, job, version_id)

    def retrieve(self, workspace: str, user: str, question: str, top_k: int,
                 history: tuple[str, ...] = ()) -> tuple[list[Source], str, list[float] | None]:
        """Fused hybrid ranking plus the embedding model and the vector used to order evidence."""
        with self.db.tx() as cx:
            require(cx, workspace, user, READ)
            ready = cx.one(
                "SELECT id FROM documents WHERE workspace_id=? AND retired=0 "
                "AND active_version_id IS NOT NULL LIMIT 1", (workspace,)
            )
        if not ready:
            return [], "", None
        # A follow-up such as "¿Y en el segundo caso?" has almost no searchable terms.
        # It is searched on its own and together with the previous question; the
        # standalone ranking keeps priority in the fusion.
        queries = [question] + ([" ".join((history[-1], question))] if history else [])
        model = self.provider.embedding_id()
        vectors = self.provider.embed(queries, query=True)
        with self.db.tx() as cx:
            require(cx, workspace, user, READ)
            rankings = [search(cx, workspace, user, query, model, vector, top_k)
                        for query, vector in zip(queries, vectors, strict=True)]
        return fuse(rankings, top_k), model, vectors[-1]

    def order_evidence(self, workspace: str, user: str, sources: list[Source],
                       model: str, vector: list[float] | None) -> list[Source]:
        """Present the already budgeted evidence in an engine-independent relevance order.

        The context budget is applied to the fused ranking first so the best lexical and
        vector hits are never displaced; only the order shown to the model changes.
        """
        with self.db.tx() as cx:
            require(cx, workspace, user, READ)
            return by_similarity(cx, sources, model, vector)

    def generate(self, question: str, sources: list, history: tuple[str, ...] = ()) -> Answer:
        if not sources:
            return Answer(ABSTENTION, "insufficient")
        answer = validated(self.provider.generate(question, sources, history), sources)
        return flag_conflicts(answer, sources)

    def chat(self, job: dict) -> None:
        conversation_id, user, workspace = job["conversation_id"], job["actor"], job["workspace_id"]
        self.phase(job, "retrieving")
        with self.db.tx() as cx:
            conversation(cx, conversation_id, user)
            current = cx.one("SELECT content,created FROM messages WHERE id=?", (job["message_id"],))
            question = current["content"]
            history = earlier_turns(cx, user, workspace, conversation_id, job["message_id"],
                                    current["created"]) if elliptical(question) else ()
        sources, model, vector = self.retrieve(workspace, user, question, json.loads(job["payload"])["top_k"],
                                               history)
        # Reserve context for system instructions, question, earlier questions and answer.
        # UTF-8 length is a conservative upper bound for text tokens in the configured model.
        budget = self.db.settings.context - 2400 - len(question.encode()) - sum(len(h.encode()) for h in history)
        selected = []
        for source in sources:
            cost = len(json.dumps(source["text"], ensure_ascii=False).encode()) + 36
            if cost <= budget:
                selected.append(source)
                budget -= cost
        selected = self.order_evidence(workspace, user, selected, model, vector)
        self.phase(job, "generating")
        answer = self.generate(question, selected, history)
        self.phase(job, "verifying")
        with self.db.tx(write=True) as cx:
            self._owned(cx, job)
            conversation(cx, conversation_id, user)
            current = get_sources(cx, workspace, user, [source["id"] for source in selected])
            if len(current) != len(selected):
                answer = Answer(ABSTENTION, "insufficient")
            message_id = uid()
            cx.execute("INSERT INTO messages(id,conversation_id,role,content,outcome,notice,created) "
                       "VALUES (?,?,'assistant',?,?,?,?)",
                       (message_id, conversation_id, answer.text, answer.outcome,
                        answer.notice if answer.outcome == "grounded" else "", time.time()))
            if answer.outcome == "grounded":
                cx.many("INSERT INTO answer_sources VALUES (?,?)", (
                    (message_id, version_id) for version_id in {s["version_id"] for s in selected}
                ))
                cx.many("INSERT INTO citations VALUES (?,?,?,?)", (
                    (message_id, chunk_id, quote, position)
                    for position, (chunk_id, quote) in enumerate(answer.citations, 1)
                ))
            self._finish(cx, job, message_id)

    def evaluate(self, job: dict) -> None:
        from .evaluation import run_evaluation

        with self.db.tx() as cx:
            require(cx, job["workspace_id"], job["actor"], AUDIT)
        report = run_evaluation(self, job)
        with self.db.tx(write=True) as cx:
            self._owned(cx, job)
            require(cx, job["workspace_id"], job["actor"], AUDIT)
            result = uid()
            cx.execute("INSERT INTO eval_runs VALUES (?,?,?,?,?,?,?)",
                       (result, job["workspace_id"], job["id"], report["dataset"],
                        self.provider.model, json.dumps(report, ensure_ascii=False), time.time()))
            self._finish(cx, job, result)

    def run_once(self) -> bool:
        job = self.claim()
        if not job:
            return False
        start = time.monotonic()
        stop = Event()
        timer = Thread(target=self._renew, args=(job, stop), daemon=True)
        timer.start()
        code = None
        retry = False
        outcome = "succeeded"
        try:
            {"ingest": self.ingest, "chat": self.chat, "eval": self.evaluate}[job["kind"]](job)
        except Obsolete:
            outcome = "obsolete"
        except Problem as exc:
            code = "access_changed" if exc.status in (403, 404) else exc.code
        except ProcessingError as exc:
            code, retry = exc.code, exc.retryable
        except Exception as exc:
            LOG.error("job_internal job_id=%s type=%s", job["id"], type(exc).__name__)
            code = "internal_error"
        finally:
            stop.set()
            timer.join()
        if code:
            outcome = code
            with self.db.tx(write=True) as cx:
                try:
                    self._owned(cx, job)
                except Obsolete:
                    return True
                self._fail(cx, job, code, retry, time.time())
        LOG.info(json.dumps({"event": "job", "job_id": job["id"], "kind": job["kind"],
                             "attempt": job["attempts"], "result": outcome,
                             "duration_ms": round((time.monotonic() - start) * 1000)}))
        return True

    def run(self, stop: Event) -> None:
        while not stop.is_set():
            try:
                worked = self.run_once()
            except Exception as exc:
                LOG.error("worker_error type=%s", type(exc).__name__)
                worked = False
            if not worked:
                stop.wait(0.5)
