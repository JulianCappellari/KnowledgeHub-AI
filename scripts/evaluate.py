import argparse
import json
import logging
import math
import platform
import tempfile
import time
from dataclasses import replace
from pathlib import Path

from apps.api.app.access import create_workspace, new_account, uid
from apps.api.app.config import ROOT, Settings
from apps.api.app.db import Database
from apps.api.app.evaluation import run_evaluation
from apps.api.app.providers import Extractive, make_provider
from apps.api.app.retrieval import search, terms, vector_value
from apps.api.app.worker import Worker


def percentile(values: list[float], fraction: float = 0.95) -> float:
    return round(sorted(values)[math.ceil(len(values) * fraction) - 1], 2)


def retrieval_benchmark(settings: Settings) -> dict:
    db = Database(settings)
    db.migrate()
    provider = Extractive()
    model = provider.embedding_id()
    with db.tx(write=True) as cx:
        user = new_account(cx, "benchmark", "synthetic-benchmark-account")["id"]
        workspace = create_workspace(cx, user, "Benchmark")["id"]
        doc_id, version_id = uid(), uid()
        cx.execute(
            "INSERT INTO documents VALUES (?,?,?,?,?,0,?)",
            (doc_id, workspace, "Synthetic benchmark", "Perf", version_id, 0),
        )
        cx.execute(
            "INSERT INTO versions VALUES (?,?,1,'benchmark.txt','synthetic',1,?,'ready',?,10000,NULL,0)",
            (version_id, doc_id, b"a", model),
        )
        rows = [
            (uid(), page, f"Sección {page}. Política de compras, archivo e inventario con código lote{page}.")
            for page in range(1, 10001)
        ]
        cx.many("INSERT INTO pages VALUES (?,?,?)", [(version_id, page, body) for _, page, body in rows])
        cx.many("INSERT INTO chunks VALUES (?,?,?,?,?,?,?)", [
            (cid, version_id, page, 0, len(body), body, " ".join(terms(body))) for cid, page, body in rows
        ])
        values = provider.embed([body for _, _, body in rows])
        cx.many("INSERT INTO embeddings VALUES (?,?,?,?)", [
            (row[0], model, len(vector), vector_value(cx, vector))
            for row, vector in zip(rows, values, strict=True)
        ])
    elapsed = []
    for number in range(31):
        query = f"política compras lote{number * 97 + 1}"
        vector = provider.embed([query], query=True)[0]
        start = time.perf_counter()
        with db.tx() as cx:
            found = search(cx, workspace, user, query, model, vector, 5)
        if not found:
            raise RuntimeError("No benchmark hits")
        if number:
            elapsed.append((time.perf_counter() - start) * 1000)
    return {"backend": "sqlite", "provider": model, "chunks": len(rows), "requests": len(elapsed),
            "retrieval_median_ms": percentile(elapsed, 0.5), "retrieval_p95_ms": percentile(elapsed)}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", choices=["extractive", "ollama"], default="extractive")
    parser.add_argument("--model")
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--benchmark", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    base = Settings()
    directory = ROOT / ".data"
    directory.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="evaluation-", dir=directory) as location:
        settings = replace(base, database_url="", data_dir=Path(location), provider=args.provider,
                           model=args.model or base.model)
        if args.benchmark:
            result = retrieval_benchmark(settings)
        else:
            db = Database(settings)
            db.migrate()
            worker = Worker(db, make_provider(settings))
            job = {"id": uid(), "payload": '{"full":true}' if args.full else "{}"}
            # The HTTP endpoint persists phases; this standalone invocation writes one report.
            worker.phase = lambda _job, _phase: None
            result = run_evaluation(worker, job)
    result["environment"] = {"platform": platform.platform(), "python": platform.python_version()}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items() if key != "results"}, indent=2))


if __name__ == "__main__":
    main()
