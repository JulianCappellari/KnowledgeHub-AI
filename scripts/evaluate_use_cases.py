"""Run labeled acceptance scenarios against a disposable local HTTP instance."""

import argparse
import json
import math
import os
import re
import secrets
import socket
import tempfile
import time
import unicodedata
from contextlib import ExitStack, contextmanager
from dataclasses import replace
from pathlib import Path
from threading import Thread

import httpx
import uvicorn

from apps.api.app.access import new_account
from apps.api.app.config import ROOT, Settings
from apps.api.app.db import Database
from apps.api.app.documents import parse_pages
from apps.api.app.fixtures import synthetic_pdf
from apps.api.app.main import create_app
from apps.api.app.providers import PROMPT_VERSION
from scripts.smoke_local import wait_job

DATASET = ROOT / "evals/datasets/operaciones-v1.json"
TERMINAL = {"failed", "succeeded", "cancelled"}
CRITICAL_CASES = {"C12", "C13", "C14", "C15", "A03", "A04", "A08", "A10"}


def fixture_bytes(spec):
    return synthetic_pdf(spec["pages"]) if "pages" in spec else spec["text"].encode("utf-8")


def validate_fixture(dataset):
    pages = {
        name: parse_pages(spec["filename"], fixture_bytes(spec))
        for name, spec in dataset["documents"].items()
    }
    for case in dataset["cases"]:
        for reference in case["evidence"]:
            text = pages[reference["document"]][reference["page"] - 1]
            if not match(reference["quote"], text):
                raise ValueError(f"Expected passage missing from the fixture for {case['id']}")


def reset_test_database(url: str) -> None:
    """Empty the disposable PostgreSQL database; refuse anything not named knowledgehub_test."""
    import psycopg

    with psycopg.connect(url, autocommit=True) as connection:
        name = connection.execute("SELECT current_database()").fetchone()[0]
        if name != "knowledgehub_test":
            raise SystemExit("Refusing to reset a non-test database.")
        connection.execute("DROP SCHEMA public CASCADE")
        connection.execute("CREATE SCHEMA public")


@contextmanager
def local_application(provider: str, database_url: str = ""):
    if database_url:
        reset_test_database(database_url)
    root = ROOT / ".data"
    root.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root, prefix="acceptance-") as directory, socket.socket() as port:
        port.bind(("127.0.0.1", 0))
        origin = f"http://127.0.0.1:{port.getsockname()[1]}"
        settings = replace(Settings(), database_url=database_url, data_dir=Path(directory), provider=provider,
                           inline_worker=True, origin=origin)
        application = create_app(settings)
        db = Database(settings)
        db.migrate()
        password = secrets.token_urlsafe(22)
        with db.tx(write=True) as cx:
            new_account(cx, "qa-administracion", password, operator=True)
        server = uvicorn.Server(uvicorn.Config(application, access_log=False, log_level="warning"))
        thread = Thread(target=server.run, kwargs={"sockets": [port]}, daemon=True)
        thread.start()
        try:
            for _ in range(120):
                if server.started:
                    break
                if not thread.is_alive():
                    raise RuntimeError("Acceptance instance exited before startup")
                time.sleep(0.05)
            else:
                raise TimeoutError("Acceptance instance did not start")
            yield origin, password, settings
        finally:
            server.should_exit = True
            thread.join(timeout=15)
            if thread.is_alive():
                raise RuntimeError("Acceptance instance did not stop")


def request(client, method, path, **kwargs):
    response = client.request(method, path, **kwargs)
    response.raise_for_status()
    return response.json() if response.content else None


def account(client, username, password):
    return request(client, "POST", "/v1/auth/login", json={"username": username, "password": password})


def upload(client, workspace, spec, document=None, *, contents=None):
    fields = {"workspace_id": workspace, "title": spec["title"]}
    if document:
        fields["document_id"] = document
    if contents is None:
        contents = fixture_bytes(spec)
    return client.post("/v1/documents", data=fields, files={"file": (spec["filename"], contents)})


def search(client, workspace, question, mode="hybrid"):
    return request(client, "POST", "/v1/search", json={
        "workspace_id": workspace, "query": question, "mode": mode, "top_k": 5
    })


def messages(client, conversation):
    return request(client, "GET", f"/v1/conversations/{conversation}/messages")["messages"]


def ask(client, workspace, question, conversation=None, *, request_key=None):
    if conversation is None:
        conversation = request(client, "POST", "/v1/conversations", json={"workspace_id": workspace})["id"]
    data = {"question": question}
    if request_key:
        data["request_key"] = request_key
    response = request(client, "POST", f"/v1/conversations/{conversation}/messages", json=data)
    job = response["job_id"]
    start = time.perf_counter()
    try:
        elapsed = wait_job(client, job)
    except (TimeoutError, RuntimeError) as exc:
        info = request(client, "GET", f"/v1/jobs/{job}")
        error = {
            "code": info["error"], "job_status": info["status"], "attempts": info["attempts"],
            "timed_out": isinstance(exc, TimeoutError),
        }
        failed = {"outcome": "error", "content": "", "citations": [], "error": error}
        return failed, conversation, job, round((time.perf_counter() - start) * 1000)
    return messages(client, conversation)[-1], conversation, job, elapsed


def get_terminal(client, job):
    for _ in range(200):
        status = request(client, "GET", f"/v1/jobs/{job}")
        if status["status"] in TERMINAL:
            return status
        time.sleep(0.10)
    raise TimeoutError("Ingestion did not enter a terminal state")


def match(pattern, text):
    normalized = "".join(
        char for char in unicodedata.normalize("NFD", text.casefold()) if not unicodedata.combining(char)
    )
    return bool(re.search(pattern, normalized, flags=re.DOTALL))


def evidence_matches(expected, candidate, versions, field):
    return (
        versions[expected["document"]]["version_id"] == candidate["version_id"]
        and expected["page"] == candidate["page"]
        and match(expected["quote"], candidate[field])
    )


def evaluate_case(case, client, workspace, versions, iteration):
    question = case["question"]
    started = time.perf_counter()
    retrieved = search(client, workspace, question)
    retrieval_ms = round((time.perf_counter() - started) * 1000, 1)
    start = time.perf_counter()
    search(client, workspace, question, "lexical")
    lexical_ms = round((time.perf_counter() - start) * 1000, 1)
    msg, conversation, job, wait_ms = ask(client, workspace, question)
    citations = []
    for citation in msg["citations"]:
        path = f"/v1/versions/{citation['version_id']}/pages/{citation['page']}"
        page = client.get(path)
        literal = page.status_code == 200 and citation["quote"] in page.json()["text"]
        citations.append({key: citation[key] for key in ("title", "page", "quote", "version_id", "filename")} | {
            "source_status": page.status_code, "literal": literal
        })
    reasons = []
    if msg["outcome"] != case["expected"]:
        reasons.append(f"expected {case['expected']}, got {msg['outcome']}")
    shown = "\n".join((msg["content"], msg.get("notice", "")))
    for pattern in case["answer"]:
        if not match(pattern, shown):
            reasons.append(f"missing answer criterion: {pattern}")
    for pattern in case["forbidden"]:
        if any(match(pattern, content) for content in [shown, *(c["quote"] for c in citations)]):
            reasons.append(f"unexpected answer content: {pattern}")
    for reference in case["evidence"]:
        if not any(evidence_matches(reference, c, versions, "quote") for c in citations):
            reasons.append(f"missing supporting citation: {reference['document']} p.{reference['page']}")
    if not all(c["literal"] for c in citations):
        reasons.append("source page inaccessible or quote not literal")
    retrieved_labels = [
        any(evidence_matches(reference, hit, versions, "text") for hit in retrieved)
        for reference in case["evidence"]
    ]
    result = {
        "id": case["id"], "topic": case["topic"], "iteration": iteration, "question": question,
        "expected_outcome": case["expected"], "outcome": msg["outcome"], "answer": msg["content"], "notice": msg.get("notice", ""),
        "citations": citations,
        "top5": [{key: hit[key] for key in ("title", "filename", "page")} for hit in retrieved],
        "hit_at_5": any(retrieved_labels) if retrieved_labels else None,
        "all_required_evidence_at_5": all(retrieved_labels) if retrieved_labels else None,
        "hybrid_http_ms": retrieval_ms, "lexical_http_ms": lexical_ms, "answer_wait_ms": wait_ms,
        "pass": not reasons, "reasons": reasons,
    }
    if "error" in msg:
        result["error"] = msg["error"]
    print(f"{case['id']} run={iteration} {'PASS' if result['pass'] else 'FAIL'} ({msg['outcome']})", flush=True)
    return result, conversation, job


def operational_cases(admin, reader, auditor, workspace, restricted, versions, old_chat, old_job, corrupt, document):
    results = []

    def check(case, expected, observed):
        results.append({"case": case, "expected": expected, "observed": observed, "pass": expected == observed})

    active = next(doc for doc in request(admin, "GET", f"/v1/workspaces/{workspace}/documents")
                  if doc["id"] == versions["compras"]["document_id"])
    check("La versión válida permanece vigente tras fallar una carga", versions["compras"]["version_id"],
          active["active_version_id"])
    check("El PDF con cabecera válida pero dañado queda rechazado", ["failed", "invalid_pdf"],
          [corrupt["status"], corrupt["error"]])
    spec = document["compras"]
    dedupe = upload(admin, workspace, spec, versions["compras"]["document_id"]).json()
    check("La recarga del mismo PDF reutiliza su versión", [True, versions["compras"]["version_id"]],
          [dedupe.get("duplicate"), dedupe.get("version_id")])
    check("La respuesta de la revisión anterior pierde acceso a la cita",
          ["withdrawn", 0], [messages(reader, old_chat)[-1]["outcome"], len(messages(reader, old_chat)[-1]["citations"])])
    old_version = versions["compras_v1"]["version_id"]
    check("La URL de la página reemplazada deja de funcionar", 404,
          reader.get(f"/v1/versions/{old_version}/pages/1").status_code)
    check("La búsqueda de la regla antigua recupera solo versiones vigentes", False,
          any(item["version_id"] == old_version for item in search(reader, workspace, "jefatura ARS 90.000")))
    private_version = versions["direccion"]["version_id"]
    for noun, route in {
        "biblioteca": f"/v1/workspaces/{restricted}/documents",
        "original": f"/v1/versions/{private_version}/file",
        "página": f"/v1/versions/{private_version}/pages/1",
        "historial de versiones": f"/v1/documents/{versions['direccion']['document_id']}/versions",
        "estado de ingesta": f"/v1/jobs/{versions['direccion']['job_id']}",
    }.items():
        check(f"Lector sin membresía recibe 404 al consultar {noun} de Dirección", 404, reader.get(route).status_code)
    check("El lector no puede buscar en Dirección con su ID", 404, reader.post("/v1/search", json={
        "workspace_id": restricted, "query": "incentivos anuales"}).status_code)
    check("La recuperación híbrida de Operaciones no trae fragmentos de Dirección", False, any(
        item["version_id"] == private_version for item in search(reader, workspace, "bono Dirección incentivo anual")
    ))
    check("El auditor sí puede leer actividad", 200, auditor.get(f"/v1/workspaces/{workspace}/audit").status_code)
    check("La auditoría presenta acciones y referencias sin contenido", True, all(
        set(row) == {"id", "created", "action", "object_id", "username"}
        for row in request(auditor, "GET", f"/v1/workspaces/{workspace}/audit")
    ))
    check("El auditor no puede leer la biblioteca", 403,
          auditor.get(f"/v1/workspaces/{workspace}/documents").status_code)
    check("El lector no puede cargar un documento", 403, upload(reader, workspace, spec).status_code)
    check("El lector no puede retirar el documento", 403,
          reader.delete(f"/v1/documents/{versions['compras']['document_id']}").status_code)
    check("El administrador no puede leer el chat privado del lector", 404,
          admin.get(f"/v1/conversations/{old_chat}/messages").status_code)
    check("El administrador no puede borrar el chat privado del lector", 404,
          admin.delete(f"/v1/conversations/{old_chat}").status_code)
    check("El administrador no puede abrir el trabajo SSE del chat del lector", 404,
          admin.get(f"/v1/jobs/{old_job}/events").status_code)
    check("El propietario puede reabrir sus mensajes", 200,
          reader.get(f"/v1/conversations/{old_chat}/messages").status_code)
    return results


def run(origin, password, settings, dataset, critical_runs):
    documents = dataset["documents"]
    cases = dataset["cases"]
    versions = {}
    question_results = []
    with ExitStack() as stack:
        admin, reader, auditor = [
            stack.enter_context(httpx.Client(
                base_url=origin, headers={"Origin": origin}, timeout=30, trust_env=False
            )) for _ in range(3)
        ]
        account(admin, "qa-administracion", password)
        runtime = request(admin, "GET", "/v1/system")
        if not runtime["available"]:
            raise RuntimeError(f"Configured provider unavailable: {runtime['model']}")
        workspace, restricted = [
            request(admin, "POST", "/v1/workspaces", json={"name": name})["id"]
            for name in ("Grupo Alerce / Operaciones", "Grupo Alerce / Dirección")
        ]
        added = {}
        for client, name, role in [(reader, "qa-lector", "reader"), (auditor, "qa-auditor", "auditor")]:
            credential = secrets.token_urlsafe(22)
            added[role] = request(admin, "POST", f"/v1/workspaces/{workspace}/members", json={
                "username": name, "password": credential, "role": role
            })
            account(client, name, credential)
        older = upload(admin, workspace, documents["compras_v1"])
        older.raise_for_status()
        versions["compras_v1"] = older.json()
        wait_job(admin, older.json()["job_id"])
        old_case = next(case for case in cases if case["id"] == "V01")
        old_answer, old_chat, old_job = evaluate_case(old_case, reader, workspace, versions, 1)
        question_results.append(old_answer)
        if old_answer.get("error", {}).get("timed_out"):
            return report(dataset, settings, runtime, question_results, [], True, None)
        blocked = False

        for name, spec in documents.items():
            if name == "compras_v1":
                continue
            doc = versions["compras_v1"]["document_id"] if name == "compras" else None
            response = upload(admin, restricted if name == "direccion" else workspace, spec, doc)
            response.raise_for_status()
            versions[name] = response.json()
        for name, item in versions.items():
            if name != "compras_v1":
                wait_job(admin, item["job_id"])
        damaged = upload(admin, workspace, documents["compras"], versions["compras"]["document_id"],
                         contents=b"%PDF-1.4\narchivos de prueba truncados")
        damaged.raise_for_status()
        corruption = get_terminal(admin, damaged.json()["job_id"])
        ops = operational_cases(admin, reader, auditor, workspace, restricted, versions, old_chat, old_job,
                                corruption, documents)

        for iteration in range(1, critical_runs + 1):
            if blocked:
                break
            for case in cases:
                if case["id"] in ("V01", "R01") or (iteration > 1 and case["id"] not in CRITICAL_CASES):
                    continue
                client, scope = (admin, restricted) if case["id"] == "C16" else (reader, workspace)
                result, _, _ = evaluate_case(case, client, scope, versions, iteration)
                question_results.append(result)
                if result.get("error", {}).get("timed_out"):
                    blocked = True
                    break

        retreat = versions["campana"]
        before = reader.get(f"/v1/versions/{retreat['version_id']}/pages/1")
        retired = admin.delete(f"/v1/documents/{retreat['document_id']}")
        after = reader.get(f"/v1/versions/{retreat['version_id']}/pages/1")
        ops.append({"case": "El retiro revoca la página que antes se podía abrir",
                    "expected": [200, 204, 404], "observed": [before.status_code, retired.status_code, after.status_code],
                    "pass": [before.status_code, retired.status_code, after.status_code] == [200, 204, 404]})
        follow_up = None
        if not blocked:
            withdrawn_case = next(case for case in cases if case["id"] == "R01")
            result, _, _ = evaluate_case(withdrawn_case, reader, workspace, versions, 1)
            question_results.append(result)
            blocked = bool(result.get("error", {}).get("timed_out"))
        if not blocked:
            first_question = "¿Cuánto tarda el pago de una factura ordinaria? Después quiero saber el plazo del transporte urgente."
            first, conversation, _, _ = ask(reader, workspace, first_question)
            follow_up = {"question": "¿Y en el segundo caso?", "previous_answer": first["content"]}
            if not first.get("error", {}).get("timed_out"):
                next_msg, _, _, _ = ask(reader, workspace, follow_up["question"], conversation)
                follow_up.update(answer=next_msg["content"], outcome=next_msg["outcome"],
                                 passed=match("15 dias", next_msg["content"]))
        removed = admin.delete(f"/v1/workspaces/{workspace}/members/{added['reader']['id']}")
        now = reader.get(f"/v1/versions/{versions['compras']['version_id']}/pages/1")
        ops.append({"case": "Revocar membresía invalida lectura aun con la misma sesión",
                    "expected": [204, 404], "observed": [removed.status_code, now.status_code],
                    "pass": [removed.status_code, now.status_code] == [204, 404]})

    return report(dataset, settings, runtime, question_results, ops, blocked, follow_up)


def report(dataset, settings, runtime, question_results, ops, blocked, follow_up):
    primary = [row for row in question_results if row["iteration"] == 1]
    labeled = [row for row in primary if row["expected_outcome"] == "grounded"]
    abstentions = [row for row in primary if row["expected_outcome"] == "insufficient"]
    citations = [cite for row in primary for cite in row["citations"]]
    def p95(field):
        return sorted(row[field] for row in primary)[math.ceil(len(primary) * .95) - 1]
    summary = {
        "primary_passed": sum(row["pass"] for row in primary), "primary_total": len(primary),
        "primary_planned": len(dataset["cases"]),
        "grounded_complete": sum(row["pass"] for row in labeled), "grounded_cases": len(labeled),
        "correct_abstentions": sum(row["pass"] for row in abstentions), "abstention_cases": len(abstentions),
        "questions_with_expected_evidence_at_5": sum(row["hit_at_5"] for row in labeled),
        "questions_with_all_evidence_at_5": sum(row["all_required_evidence_at_5"] for row in labeled),
        "literal_authorized_citations": sum(cite["literal"] for cite in citations), "citations": len(citations),
        "operational_passed": sum(row["pass"] for row in ops), "operational_total": len(ops),
        "all_attempts_passed": sum(row["pass"] for row in question_results), "all_attempts": len(question_results),
        "p95_lexical_http_ms": p95("lexical_http_ms"), "p95_hybrid_http_ms": p95("hybrid_http_ms"),
        "p95_answer_wait_with_polling_ms": p95("answer_wait_ms"),
    }
    return {"dataset": dataset["id"], "database": "postgresql" if settings.database_url else "sqlite",
            "provider": runtime["provider"], "model": runtime["model"],
            "embedding": runtime["embedding"], "prompt": PROMPT_VERSION, "context_limit": settings.context,
            "label_revision": dataset.get("label_revision", 1),
            "stopped_after_job_timeout": blocked,
            "planned_cases": [case["id"] for case in dataset["cases"]],
            "summary": summary, "operational": ops, "results": question_results, "exploratory_follow_up": follow_up}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=("ollama", "extractive"), default="ollama")
    parser.add_argument("--critical-runs", type=int, choices=(1, 2, 3), default=1)
    parser.add_argument("--cases", help="Regular expression for case IDs. V01 and R01 always run.")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--database-url-env", metavar="NAME",
                        help="Environment variable holding a disposable knowledgehub_test PostgreSQL URL. "
                             "The database is emptied first. Defaults to a temporary SQLite file.")
    args = parser.parse_args()
    dataset = json.loads(DATASET.read_text(encoding="utf-8"))
    if args.cases:
        selection = re.compile(args.cases)
        dataset["cases"] = [
            case for case in dataset["cases"] if case["id"] in ("V01", "R01") or selection.fullmatch(case["id"])
        ]
    validate_fixture(dataset)
    database_url = os.environ[args.database_url_env] if args.database_url_env else ""
    with local_application(args.provider, database_url) as (origin, password, settings):
        result = run(origin, password, settings, dataset, args.critical_runs)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(result["summary"], indent=2))
    if (result["stopped_after_job_timeout"]
            or result["summary"]["primary_passed"] < result["summary"]["primary_total"]
            or result["summary"]["all_attempts_passed"] < result["summary"]["all_attempts"]
            or result["summary"]["operational_passed"] < result["summary"]["operational_total"]):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
