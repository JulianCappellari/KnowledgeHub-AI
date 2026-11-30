import json
import os
import time
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from apps.api.app.access import create_workspace, new_account, set_member
from apps.api.app.config import Settings
from apps.api.app.errors import ABSTENTION, ProcessingError
from apps.api.app.fixtures import manual_pdf
from apps.api.app.main import create_app
from apps.api.app.providers import Draft, Extractive, Reference
from apps.api.app.retrieval import get_sources

ORIGIN = "http://127.0.0.1:8000"
PASSWORD = "synthetic-test-account"


@pytest.fixture
def env(tmp_path):
    url = os.getenv("KH_TEST_DATABASE_URL", "")
    settings = Settings(database_url=url, data_dir=tmp_path, provider="extractive")
    if url:
        # The explicit test URL must target a disposable database.
        import psycopg
        with psycopg.connect(url, autocommit=True) as connection:
            name = connection.execute("SELECT current_database()").fetchone()[0]
            assert name == "knowledgehub_test", "Refusing to reset a non-test database."
            connection.execute("DROP SCHEMA public CASCADE")
            connection.execute("CREATE SCHEMA public")
    app = create_app(settings)
    with TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN}) as client:
        db = app.state.db
        with db.tx(write=True) as cx:
            admin = new_account(cx, "test-admin", PASSWORD, operator=True)
            reader = new_account(cx, "test-reader", PASSWORD)
            stranger = new_account(cx, "test-other", PASSWORD)
            auditor = new_account(cx, "test-auditor", PASSWORD)
            space = create_workspace(cx, admin["id"], "Example workspace")
            hidden = create_workspace(cx, stranger["id"], "Private workspace")
            set_member(cx, space["id"], admin["id"], reader["id"], "reader")
            set_member(cx, space["id"], admin["id"], auditor["id"], "auditor")
        log_in(client, "test-admin")
        yield client, app.state.worker, space["id"], hidden["id"], reader["id"]


def log_in(client, name):
    response = client.post("/v1/auth/login", json={"username": name, "password": PASSWORD})
    assert response.status_code == 200, response.text
    assert "HttpOnly" in response.headers["set-cookie"]


def upload(client, workspace, name="proc.txt", content=None, document_id=None):
    fields = {"workspace_id": workspace}
    if document_id:
        fields["document_id"] = document_id
    return client.post("/v1/documents", data=fields, files={"file": (
        name, content if content is not None else b"Finanzas autoriza las compras mayores a 50000 pesos."
    )})


def assert_code(response, expected):
    assert response.status_code == expected, response.text


def start_chat(client, workspace, question="¿Quién autoriza las compras mayores?"):
    convo = client.post("/v1/conversations", json={"workspace_id": workspace})
    assert_code(convo, 201)
    cid = convo.json()["id"]
    result = client.post(f"/v1/conversations/{cid}/messages", json={"question": question})
    assert_code(result, 202)
    return cid, result.json()["job_id"]


def newest(client, cid):
    return client.get(f"/v1/conversations/{cid}/messages").json()["messages"][-1]


def test_roles_and_session(env):
    client, _, space, hidden, reader = env
    assert len(client.get("/v1/workspaces").json()) == 1
    assert_code(client.post("/v1/workspaces", json={"name": "Second"}), 201)
    assert_code(client.post(f"/v1/workspaces/{space}/members",
                            json={"username": "new-editor", "password": PASSWORD, "role": "editor"}), 201)
    assert_code(client.patch(f"/v1/workspaces/{space}/members/{reader}", json={"role": "reader"}), 204)
    assert_code(client.get(f"/v1/workspaces/{hidden}/documents"), 404)
    assert_code(client.post("/v1/conversations", json={"workspace_id": space}, headers={"Origin": "https://invalid.example"}), 403)
    assert_code(client.post("/v1/auth/logout"), 204)
    assert_code(client.get("/v1/auth/me"), 401)
    log_in(client, "test-reader")
    assert_code(client.get(f"/v1/workspaces/{space}/members"), 403)
    assert_code(client.post("/v1/workspaces", json={"name": "Denied"}), 403)
    assert_code(upload(client, space), 403)


def test_pdf_pipeline_offsets_duplicate_and_page_access(env):
    client, worker, space, _, _ = env
    first = upload(client, space, "manual.pdf", manual_pdf())
    assert_code(first, 202)
    item = first.json()
    duplicate = upload(client, space, "manual.pdf", manual_pdf()).json()
    assert duplicate == {**item, "duplicate": True}
    assert client.get(f"/v1/jobs/{item['job_id']}").json()["status"] == "queued"
    assert worker.run_once()
    assert client.get(f"/v1/jobs/{item['job_id']}").json()["status"] == "succeeded"
    pdf = client.get(f"/v1/versions/{item['version_id']}/file")
    assert pdf.content.startswith(b"%PDF")
    assert pdf.headers["content-disposition"].startswith("attachment")
    hits = client.post("/v1/search", json={"workspace_id": space, "query": "validación tributaria"}).json()
    assert hits and hits[0]["page"] == 2
    for hit in hits:
        page = client.get(f"/v1/versions/{hit['version_id']}/pages/{hit['page']}").json()
        assert page["text"][hit["start_offset"]:hit["end_offset"]] == hit["text"]
    assert_code(client.get(f"/v1/versions/{item['version_id']}/pages/999"), 404)
    assert_code(upload(client, space, "bad.pdf", b"not-pdf"), 422)
    assert_code(upload(client, space, "binary.txt", b"\xff"), 422)
    log_in(client, "test-other")
    assert_code(client.get(f"/v1/versions/{item['version_id']}/file"), 404)


def test_versions_publish_atomically_and_retire(env):
    client, worker, space, _, _ = env
    first = upload(client, space).json()
    worker.run_once()
    cid, _ = start_chat(client, space)
    worker.run_once()
    old = newest(client, cid)
    assert old["outcome"] == "grounded"
    corrupt = upload(client, space, "damaged.pdf", b"%PDF-1.4\nbroken",
                     document_id=first["document_id"]).json()
    worker.run_once()
    assert client.get(f"/v1/jobs/{corrupt['job_id']}").json()["error"] == "invalid_pdf"
    assert client.get(f"/v1/workspaces/{space}/documents").json()[0]["active_version_id"] == first["version_id"]
    replacement = upload(client, space, "new.md", b"Direccion autoriza las compras mayores de 70000 pesos.",
                         document_id=first["document_id"]).json()
    assert_code(client.get(f"/v1/versions/{replacement['version_id']}/pages/1"), 404)
    worker.run_once()
    assert client.get(f"/v1/workspaces/{space}/documents").json()[0]["active_version_id"] == replacement["version_id"]
    assert newest(client, cid)["outcome"] == "withdrawn"
    assert client.get(f"/v1/messages/{old['id']}/citations").json() == []
    assert_code(client.get(f"/v1/versions/{first['version_id']}/pages/1"), 404)
    log_in(client, "test-reader")
    assert_code(client.delete(f"/v1/documents/{first['document_id']}"), 403)
    log_in(client, "test-admin")
    assert_code(client.delete(f"/v1/documents/{first['document_id']}"), 204)
    assert client.post("/v1/search", json={"workspace_id": space, "query": "compras mayores"}).json() == []
    with worker.db.tx() as cx:
        assert not cx.one("SELECT id FROM versions WHERE document_id=?", (first["document_id"],))


def test_rag_authorization_and_abstention(env):
    client, worker, space, hidden, _ = env
    upload(client, space)
    log_in(client, "test-other")
    secret = upload(client, hidden, "secret.md", b"El ingrediente centinela es meloncobalto.").json()
    worker.run_once()
    worker.run_once()
    log_in(client, "test-reader")
    response = client.post("/v1/search", json={"workspace_id": hidden, "query": "meloncobalto"})
    assert_code(response, 404)
    result = client.post("/v1/search", json={"workspace_id": space, "query": "meloncobalto"}).json()
    assert not any(hit["version_id"] == secret["version_id"] for hit in result)
    cid, job = start_chat(client, space)
    worker.run_once()
    assert newest(client, cid)["citations"]
    stream = client.get(f"/v1/jobs/{job}/events")
    assert "event-stream" in stream.headers["content-type"]
    assert '"succeeded"' in stream.text
    cid2, _ = start_chat(client, space, "¿Cuál es el ingrediente centinela meloncobalto?")
    worker.run_once()
    assert newest(client, cid2)["content"] == ABSTENTION
    log_in(client, "test-admin")
    assert_code(client.get(f"/v1/conversations/{cid}/messages"), 404)
    assert_code(client.delete(f"/v1/conversations/{cid}"), 404)
    assert_code(client.get(f"/v1/jobs/{job}"), 404)
    log_in(client, "test-reader")
    assert_code(client.delete(f"/v1/conversations/{cid}"), 204)
    assert_code(client.get(f"/v1/conversations/{cid}/messages"), 404)


def test_mid_generation_retirement_and_permission_changes(env):
    client, worker, space, _, reader = env
    item = upload(client, space).json()
    worker.run_once()
    log_in(client, "test-reader")
    cid, _ = start_chat(client, space)

    class RetiringProvider(Extractive):
        def generate(self, question, sources, history=()):
            log_in(client, "test-admin")
            assert_code(client.delete(f"/v1/documents/{item['document_id']}"), 204)
            log_in(client, "test-reader")
            return super().generate(question, sources, history)

    worker.provider = RetiringProvider()
    worker.run_once()
    assert newest(client, cid)["outcome"] == "insufficient"
    log_in(client, "test-admin")
    upload(client, space, content=b"El responsable aprueba compras menores de 1000 pesos.")
    worker.provider = Extractive()
    worker.run_once()
    log_in(client, "test-reader")
    cid, jid = start_chat(client, space, "¿Quién aprueba compras menores?")

    class RevokingProvider(Extractive):
        def generate(self, question, sources, history=()):
            log_in(client, "test-admin")
            assert_code(client.delete(f"/v1/workspaces/{space}/members/{reader}"), 204)
            return super().generate(question, sources, history)

    worker.provider = RevokingProvider()
    worker.run_once()
    log_in(client, "test-reader")
    assert_code(client.get(f"/v1/conversations/{cid}/messages"), 404)
    with worker.db.tx() as cx:
        assert cx.one("SELECT error FROM jobs WHERE id=?", (jid,))["error"] == "access_changed"
        assert not cx.one("SELECT id FROM messages WHERE conversation_id=? AND role='assistant'", (cid,))


def test_cancel_retry_reindex_and_worker_recovery(env):
    client, worker, space, _, _ = env
    item = upload(client, space).json()
    vid, job = item["version_id"], item["job_id"]
    assert_code(client.post(f"/v1/versions/{vid}/cancel"), 202)
    assert not worker.run_once()
    assert client.get(f"/v1/jobs/{job}").json()["status"] == "cancelled"
    assert_code(client.post(f"/v1/versions/{vid}/cancel"), 409)
    assert_code(client.post(f"/v1/versions/{vid}/retry"), 202)
    started = worker.claim()
    assert started["id"] == job
    with worker.db.tx(write=True) as cx:
        cx.execute("UPDATE jobs SET lease_until=? WHERE id=?", (time.time() - 1, job))
    assert worker.claim() is None
    with worker.db.tx(write=True) as cx:
        cx.execute("UPDATE jobs SET available=? WHERE id=?", (time.time() - 1, job))
    assert worker.run_once()
    assert client.get(f"/v1/jobs/{job}").json()["attempts"] == 2
    assert_code(client.post(f"/v1/versions/{vid}/reindex"), 202)
    assert client.get(f"/v1/versions/{vid}/pages/1").status_code == 200
    worker.run_once()
    with worker.db.tx() as cx:
        assert len(cx.all("SELECT id FROM chunks WHERE version_id=?", (vid,))) == 1


def test_failed_embedding_preserves_existing_index(env):
    client, worker, space, _, _ = env
    item = upload(client, space).json()
    worker.run_once()
    other = upload(client, space, "another.txt", b"Un texto de prueba diferente.", item["document_id"]).json()

    class Offline(Extractive):
        def embed(self, texts, *, query=False):
            raise ProcessingError("model_unavailable")

    worker.provider = Offline()
    worker.run_once()
    assert client.get(f"/v1/jobs/{other['job_id']}").json()["status"] == "failed"
    assert client.get(f"/v1/versions/{item['version_id']}/pages/1").status_code == 200


def test_blank_pdf_is_marked_requires_ocr(env):
    client, worker, space, _, _ = env
    writer = PdfWriter()
    writer.add_blank_page(width=600, height=800)
    output = BytesIO()
    writer.write(output)
    item = upload(client, space, "blank.pdf", output.getvalue()).json()
    worker.run_once()
    assert client.get(f"/v1/jobs/{item['job_id']}").json()["error"] == "requires_ocr"


def test_model_output_must_reference_exact_evidence(env):
    client, worker, space, _, _ = env
    upload(client, space)
    worker.run_once()

    class InvalidCitation(Extractive):
        def generate(self, question, sources, history=()):
            return Draft(scope_check="", answer="Texto sin evidencia", insufficient_evidence=False,
                         citations=[Reference(id="1", quote="Un extracto que no existe.")])

    worker.provider = InvalidCitation()
    cid, _ = start_chat(client, space)
    worker.run_once()
    assert newest(client, cid)["outcome"] == "insufficient"


def test_evaluation_export_and_audit(env):
    client, worker, space, _, _ = env
    log_in(client, "test-reader")
    assert_code(client.get(f"/v1/workspaces/{space}/audit"), 403)
    assert_code(client.post("/v1/eval-runs", json={"workspace_id": space}), 403)
    log_in(client, "test-auditor")
    assert_code(client.get(f"/v1/workspaces/{space}/documents"), 403)
    response = client.post("/v1/eval-runs", json={"workspace_id": space})
    assert_code(response, 202)
    assert_code(client.post("/v1/eval-runs", json={"workspace_id": space}), 409)
    worker.run_once()
    job = client.get(f"/v1/jobs/{response.json()['job_id']}").json()
    assert job["status"] == "succeeded", job
    exported = client.get(f"/v1/eval-runs/{job['result_id']}/export")
    assert_code(exported, 200)
    assert exported.json()["cases"] == 10
    assert exported.json()["leaks"] == 0
    audit = client.get(f"/v1/workspaces/{space}/audit").json()
    assert any(event["action"] == "eval.completed" for event in audit)
    assert all(set(event) == {"id", "created", "action", "object_id", "username"} for event in audit)
    log_in(client, "test-other")
    assert_code(client.get(f"/v1/eval-runs/{job['result_id']}/export"), 404)


def test_vector_models_never_mix(env):
    client, worker, space, _, _ = env
    item = upload(client, space).json()
    worker.run_once()
    with worker.db.tx(write=True) as cx:
        cx.execute("UPDATE embeddings SET model_id=?", ("a-different-model",))
    query = {"workspace_id": space, "query": "compras mayores"}
    assert client.post("/v1/search", json={**query, "mode": "vector"}).json() == []
    hits = client.post("/v1/search", json={**query, "mode": "lexical"}).json()
    assert hits[0]["version_id"] == item["version_id"]
    with worker.db.tx() as cx:
        assert get_sources(cx, space, "invalid-user", [hits[0]["id"]]) == {}


def test_payload_bounds_and_validation(env):
    client, _, space, _, _ = env
    assert_code(client.post("/v1/workspaces", content=b"x" * 33000), 413)
    response = client.post("/v1/auth/login", json={"username": "test-admin", "password": "x" * 129})
    assert_code(response, 422)
    assert len(json.dumps(response.json())) < 500
    assert_code(client.post("/v1/search", json={"workspace_id": space, "query": "a", "top_k": 1000}), 422)


NORMA = "La rendición de viáticos locales debe presentarse dentro de 5 días hábiles contados desde el regreso."
GUIA = "La rendición de viáticos locales debe presentarse dentro de 7 días hábiles contados desde el regreso."


def test_conflicting_current_sources_are_cited_and_flagged(env):
    client, worker, space, _, _ = env
    upload(client, space, "norma.md", NORMA.encode())
    upload(client, space, "guia.txt", ("Guía operativa vigente.\n\n" + GUIA).encode())
    worker.run_once()
    worker.run_once()
    log_in(client, "test-reader")
    cid, _ = start_chat(client, space, "¿Cuántos días hábiles hay para la rendición de viáticos locales?")
    worker.run_once()
    message = newest(client, cid)
    assert message["outcome"] == "grounded"
    assert "no coinciden" in message["notice"] and "no coinciden" not in message["content"]
    assert "5 días" in message["notice"] and "7 días" in message["notice"]
    quotes = {citation["quote"] for citation in message["citations"]}
    assert quotes == {NORMA, GUIA}
    for citation in message["citations"]:
        page = client.get(f"/v1/versions/{citation['version_id']}/pages/{citation['page']}").json()
        assert citation["quote"] in page["text"]


def test_consistent_or_same_document_statements_are_not_conflicts():
    from apps.api.app.conflicts import find_conflicts

    def source(chunk, document, text):
        return {"id": chunk, "document_id": document, "text": text, "title": document}

    same_figure = [source("a", "d1", NORMA), source("b", "d2", "Recordá: " + NORMA)]
    assert not find_conflicts((("a", NORMA),), same_figure)
    same_document = [source("a", "d1", NORMA), source("b", "d1", GUIA)]
    assert not find_conflicts((("a", NORMA),), same_document)
    unrelated = [source("a", "d1", NORMA), source("b", "d2", "El pase QR dura 7 días para visitantes externos.")]
    assert not find_conflicts((("a", NORMA),), unrelated)
    conflicting = [source("a", "d1", NORMA), source("b", "d2", GUIA)]
    assert [c.other.text for c in find_conflicts((("a", "5 días hábiles"),), conflicting)] == [GUIA]


def test_follow_up_questions_use_the_previous_question(env):
    client, worker, space, _, _ = env
    upload(client, space, "pagos.md", b"Las facturas ordinarias se pagan a los 30 dias de recibidas.")
    upload(client, space, "transporte.md", b"El transporte urgente se contrata con 15 dias de anticipacion.")
    worker.run_once()
    worker.run_once()
    seen = []

    class Recording(Extractive):
        def generate(self, question, sources, history=()):
            seen.append((history, [source["text"] for source in sources]))
            return super().generate(question, sources, history)

    worker.provider = Recording()
    cid, _ = start_chat(client, space, "¿Cuándo se pagan las facturas ordinarias? Luego quiero el transporte urgente.")
    worker.run_once()
    assert seen[-1][0] == ()
    assert_code(client.post(f"/v1/conversations/{cid}/messages", json={"question": "¿Y en el segundo caso?"}), 202)
    worker.run_once()
    history, texts = seen[-1]
    # The first answer was an abstention, so only the question is carried over.
    assert history == ("¿Cuándo se pagan las facturas ordinarias? Luego quiero el transporte urgente.",)
    assert any("transporte urgente" in text for text in texts)
    assert_code(client.post(f"/v1/conversations/{cid}/messages",
                            json={"question": "¿Con cuántos días de anticipación se contrata el transporte urgente?"}), 202)
    worker.run_once()
    assert seen[-1][0] == ()


def test_elliptical_detection():
    from apps.api.app.worker import elliptical

    assert elliptical("¿Y en el segundo caso?")
    assert elliptical("¿Y eso quién lo aprueba?")
    assert elliptical("What about the second one?")
    assert not elliptical("¿Qué tipo de pase recibe una persona externa y quién lo autoriza?")


def test_internal_evidence_numbers_are_removed_from_answers():
    from apps.api.app.providers import validated

    source = {"id": "chunk", "text": NORMA}
    draft = Draft(scope_check="", insufficient_evidence=False,
                  answer="Uno indica 5 días hábiles (evidence ID 1) y otro 7 (ID 1 y 2)(evidence ID: 3).",
                  citations=[Reference(id="1", quote=NORMA)])
    assert validated(draft, [source]).text == "Uno indica 5 días hábiles y otro 7."


def test_named_role_conflicts_and_thousand_separators():
    from apps.api.app.conflicts import find_conflicts

    first = "Las compras ordinarias de hasta ARS 150.000 las aprueba la jefatura del área."
    second = "Las compras ordinarias de hasta ARS 150.000 las aprueba Finanzas del área."
    rewording = "Las compras ordinarias de hasta ARS 150.000 las aprueba siempre la jefatura del área."
    sources = [{"id": "a", "document_id": "d1", "text": first, "title": "Política"},
               {"id": "b", "document_id": "d2", "text": second, "title": "Guía"},
               {"id": "c", "document_id": "d3", "text": rewording, "title": "Resumen"}]
    found = find_conflicts((("a", first),), sources)
    assert [conflict.other.text for conflict in found] == [second]
    assert found[0].cited.text == first


def test_withdrawn_answers_drop_notice_and_are_not_reused_as_context(env):
    client, worker, space, _, _ = env
    norma = upload(client, space, "norma.md", NORMA.encode()).json()
    upload(client, space, "guia.txt", GUIA.encode())
    worker.run_once()
    worker.run_once()
    seen = []

    class Recording(Extractive):
        def generate(self, question, sources, history=()):
            seen.append(history)
            return super().generate(question, sources, history)

    worker.provider = Recording()
    cid, _ = start_chat(client, space, "¿Cuántos días hábiles hay para la rendición de viáticos locales?")
    worker.run_once()
    assert newest(client, cid)["notice"]
    assert_code(client.delete(f"/v1/documents/{norma['document_id']}"), 204)
    withdrawn = client.get(f"/v1/conversations/{cid}/messages").json()["messages"][-1]
    assert withdrawn["outcome"] == "withdrawn" and withdrawn["notice"] == ""
    assert_code(client.post(f"/v1/conversations/{cid}/messages", json={"question": "¿Y eso?"}), 202)
    worker.run_once()
    assert seen[-1] == ("¿Cuántos días hábiles hay para la rendición de viáticos locales?",)


def test_evidence_order_follows_query_similarity(env):
    client, worker, space, _, _ = env
    upload(client, space, "a.md", b"El comedor abre a las ocho y cierra a las quince horas.")
    upload(client, space, "b.md", b"La rendicion de viaticos locales vence a los cinco dias habiles.")
    worker.run_once()
    worker.run_once()
    from apps.api.app.retrieval import by_similarity, search

    with worker.db.tx() as cx:
        user = cx.one("SELECT id FROM users WHERE username='test-admin'")["id"]
        model = worker.provider.embedding_id()
        vector = worker.provider.embed(["rendicion de viaticos locales"], query=True)[0]
        found = search(cx, space, user, "comedor viaticos", model, vector, 5, "lexical")
        ordered = by_similarity(cx, list(reversed(found)), model, vector)
    assert len(ordered) == 2 and "viaticos" in ordered[0]["text"]


def test_follow_up_carries_the_previous_grounded_answer(env):
    client, worker, space, _, _ = env
    upload(client, space, "pagos.md", b"Las facturas ordinarias se pagan a los 30 dias de recibidas.")
    worker.run_once()
    seen = []

    class Recording(Extractive):
        def generate(self, question, sources, history=()):
            seen.append(history)
            return super().generate(question, sources, history)

    worker.provider = Recording()
    cid, _ = start_chat(client, space, "¿A los cuántos días se pagan las facturas ordinarias recibidas?")
    worker.run_once()
    assert newest(client, cid)["outcome"] == "grounded"
    assert_code(client.post(f"/v1/conversations/{cid}/messages", json={"question": "¿Y eso quién lo aprueba?"}), 202)
    worker.run_once()
    assert seen[-1] == ("¿A los cuántos días se pagan las facturas ordinarias recibidas?\n"
                        "Respuesta anterior: Las facturas ordinarias se pagan a los 30 dias de recibidas.",)


def test_follow_up_retrieval_is_not_crowded_out_by_look_alike_noise(env):
    client, worker, space, _, _ = env
    upload(client, space, "pagos.md", b"Las facturas ordinarias se pagan a los 30 dias de recibidas.")
    upload(client, space, "transporte.md", b"El transporte urgente se paga a los 15 dias de recibido.")
    for number, text in enumerate((
        "En el segundo caso de uso del comedor se reserva una mesa.",
        "El segundo caso de prueba del laboratorio usa el armario violeta.",
        "Cada caso del segundo piso se registra en el libro de guardia.",
    )):
        upload(client, space, f"ruido-{number}.md", text.encode())
    for _ in range(5):
        worker.run_once()
    seen = []

    class Recording(Extractive):
        def generate(self, question, sources, history=()):
            seen.append([source["text"] for source in sources])
            return super().generate(question, sources, history)

    worker.provider = Recording()
    convo = client.post("/v1/conversations", json={"workspace_id": space}).json()["id"]
    for question in ("¿Cuándo se pagan las facturas ordinarias? Luego quiero el transporte urgente.",
                     "¿Y en el segundo caso?"):
        assert_code(client.post(f"/v1/conversations/{convo}/messages",
                                json={"question": question, "top_k": 2}), 202)
        worker.run_once()
    assert any("transporte urgente" in text for text in seen[-1]), seen[-1]
