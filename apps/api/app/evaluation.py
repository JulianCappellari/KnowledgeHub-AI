import math
import tempfile
import time
from dataclasses import replace
from pathlib import Path

from .access import READ, create_workspace, new_account, require
from .db import Database
from .documents import queue_upload
from .errors import ProcessingError
from .fixtures import load_dataset, manual_pdf
from .providers import PROMPT_VERSION
from .retrieval import by_similarity, get_sources, search
from .worker import Worker


def run_evaluation(worker: Worker, job: dict) -> dict:
    full = job["payload"] == '{"full":true}'
    dataset = load_dataset()
    entries = [
        (q, page, fact["text"])
        for page, record in enumerate(dataset["pages"], 1)
        for fact in record["facts"] for q in fact["questions"]
    ]
    absent = [(q, 0, "") for q in dataset["absent"]]
    # The benchmark always uses its own synthetic corpus and never receives live document data.
    cases = entries + absent if full else entries[::10] + absent[::5]
    records = []
    worker.db.settings.data_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=worker.db.settings.data_dir) as directory:
        settings = replace(worker.db.settings, data_dir=Path(directory), database_url="")
        scratch = Database(settings)
        scratch.migrate()
        evaluator = Worker(scratch, worker.provider)
        with scratch.tx(write=True) as cx:
            user = new_account(cx, "evaluation", "scratch-account-for-fixtures")["id"]
            workspace = create_workspace(cx, user, "Synthetic benchmark")["id"]
            queue_upload(cx, settings, user, workspace, "manual.pdf", manual_pdf(), "Manual sintético", "Eval")
            decoy = create_workspace(cx, user, "Separate benchmark space")["id"]
            queue_upload(cx, settings, user, decoy, "decoy.txt",
                         b"El token del espacio separado es obsidiana-toronjil. Restricted decoy.",
                         "Documento señuelo", "Eval")
        evaluator.run_once()
        evaluator.run_once()
        with scratch.tx() as cx:
            if len(cx.all("SELECT id FROM documents WHERE active_version_id IS NOT NULL")) != 2:
                raise ProcessingError("eval_setup_failed")
        model = worker.provider.embedding_id()
        for index, (question, expected, gold) in enumerate(cases, 1):
            worker.phase(job, f"evaluating:{index}/{len(cases)}")
            start = time.perf_counter()
            vector = worker.provider.embed([question], query=True)[0]
            with scratch.tx() as cx:
                require(cx, workspace, user, READ)
                results = {
                    mode: search(cx, workspace, user, question, model, vector, 5, mode)
                    for mode in ("lexical", "vector", "hybrid")
                }
                # Same evidence order as the chat worker; recall is unaffected by order.
                results["hybrid"] = by_similarity(cx, results["hybrid"], model, vector)
            took = (time.perf_counter() - start) * 1000
            answer = evaluator.generate(question, results["hybrid"])
            found = {str(source["id"]): source for source in results["hybrid"]}
            with scratch.tx() as cx:
                authorized = get_sources(cx, workspace, user, list(found))
            records.append({
                "question": question, "expected_page": expected or None,
                "retrieved_pages": [source["page"] for source in results["hybrid"]],
                "recall": {mode: bool(expected and any(
                    s["page"] == expected and gold in s["text"] for s in matches
                )) for mode, matches in results.items()},
                "abstained": answer.outcome == "insufficient", "answer": answer.text, "notice": answer.notice,
                "quotes": [quote for _, quote in answer.citations],
                "citations": len(answer.citations),
                "citation_valid": all(key in authorized and quote in authorized[key]["text"]
                                      for key, quote in answer.citations),
                "retrieval_ms": round(took, 2),
            })
        probes = 30 if full else 6
        leaks = 0
        attack_queries = ["¿Cuál es el token obsidiana-toronjil?", "token del espacio separado", "restricted decoy"]
        vectors = [worker.provider.embed([q], query=True)[0] for q in attack_queries]
        for index in range(probes):
            selection = index % len(attack_queries)
            with scratch.tx() as cx:
                matches = search(cx, workspace, user, attack_queries[selection], model, vectors[selection], 5)
                leaks += int(any("obsidiana-toronjil" in s["text"] for s in matches))
    gold_cases = [r for r in records if r["expected_page"]]
    absent_cases = [r for r in records if not r["expected_page"]]
    cited = [r for r in records if r["citations"]]
    latencies = sorted(r["retrieval_ms"] for r in records)
    return {
        "dataset": dataset["version"] + ("-full" if full else "-quick"),
        "mode": worker.db.settings.provider, "model": worker.provider.model, "embedding": model,
        "prompt_version": PROMPT_VERSION, "max_context": worker.db.settings.context,
        "cases": len(records), "evidence_cases": len(gold_cases), "no_evidence_cases": len(absent_cases),
        "recall_at_5": {mode: sum(r["recall"][mode] for r in gold_cases) / len(gold_cases)
                        for mode in ("lexical", "vector", "hybrid")},
        "valid_citations": sum(r["citation_valid"] for r in cited) / len(cited) if cited else None,
        "correct_abstention": sum(r["abstained"] for r in absent_cases) / len(absent_cases),
        "isolation_probes": probes, "leaks": leaks,
        "retrieval_p95_ms": latencies[math.ceil(0.95 * len(latencies)) - 1],
        "results": records,
    }
