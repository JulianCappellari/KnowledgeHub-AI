"""Evaluate KnowledgeHub on your own authorized documents.

Point it at a folder of PDF, TXT or Markdown files and a JSON file of questions. It loads
the files into a disposable local instance (temporary SQLite, deleted afterwards), asks
every question over HTTP and writes a report plus a review sheet for human checking.
Nothing leaves this computer; the documents are never written to the repository.

questions.json:
[
  {"id": "Q01", "question": "¿Quién aprueba una compra de 200.000?",
   "expected": "grounded", "answer": ["finanzas"], "evidence": ["aprobación de Finanzas"]},
  {"id": "Q02", "question": "¿Cuál es el horario del comedor?", "expected": "insufficient"}
]
"answer" and "evidence" are optional regular expressions (accents and case are ignored):
the first are checked against the answer and its notice, the second against the cited quotes.
"""

import argparse
import csv
import json
import time
from pathlib import Path

import httpx

from apps.api.app.documents import EXTENSIONS
from scripts.evaluate_use_cases import account, ask, local_application, match, request
from scripts.smoke_local import wait_job

FIELDS = ("id", "question", "expected", "outcome", "pass", "answer", "notice", "citations",
          "reasons", "supported_by_quotes", "reviewer_notes")


def load_questions(path: Path) -> list[dict]:
    items = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(items, list) or not items:
        raise SystemExit("questions file must be a non-empty JSON list")
    for number, item in enumerate(items, 1):
        item.setdefault("id", f"Q{number:02d}")
        if not isinstance(item.get("question"), str) or item.get("expected") not in ("grounded", "insufficient"):
            raise SystemExit(f"{item['id']}: needs 'question' and expected 'grounded' or 'insufficient'")
    return items


def run(origin: str, password: str, files: list[Path], questions: list[dict]) -> dict:
    with httpx.Client(base_url=origin, headers={"Origin": origin}, timeout=30, trust_env=False) as client:
        account(client, "qa-administracion", password)
        workspace = request(client, "POST", "/v1/workspaces", json={"name": "Corpus propio"})["id"]
        loaded = []
        for path in files:
            response = client.post("/v1/documents", data={"workspace_id": workspace, "title": path.stem},
                                   files={"file": (path.name, path.read_bytes())})
            if response.status_code != 202:
                loaded.append({"file": path.name, "status": "rejected", "error": response.json().get("code")})
                continue
            job = response.json()["job_id"]
            try:
                wait_job(client, job)
                loaded.append({"file": path.name, "status": "ready"})
            except (TimeoutError, RuntimeError):
                info = request(client, "GET", f"/v1/jobs/{job}")
                loaded.append({"file": path.name, "status": info["status"], "error": info["error"]})
        rows = []
        for item in questions:
            started = time.perf_counter()
            msg, _, _, _ = ask(client, workspace, item["question"])
            shown = "\n".join((msg.get("content", ""), msg.get("notice", "")))
            quotes = [citation["quote"] for citation in msg.get("citations", [])]
            reasons = []
            if msg["outcome"] != item["expected"]:
                reasons.append(f"expected {item['expected']}, got {msg['outcome']}")
            reasons += [f"answer lacks {p}" for p in item.get("answer", []) if not match(p, shown)]
            reasons += [f"no citation matches {p}" for p in item.get("evidence", [])
                        if not any(match(p, quote) for quote in quotes)]
            rows.append({
                "id": item["id"], "question": item["question"], "expected": item["expected"],
                "outcome": msg["outcome"], "pass": not reasons, "answer": msg.get("content", ""),
                "notice": msg.get("notice", ""),
                "citations": [f"{c['title']} p.{c['page']}: {c['quote']}" for c in msg.get("citations", [])],
                "reasons": reasons, "wait_ms": round((time.perf_counter() - started) * 1000),
                "error": msg.get("error"),
            })
            print(f"{item['id']} {'PASS' if not reasons else 'FAIL'} ({msg['outcome']})", flush=True)
        runtime = request(client, "GET", "/v1/system")
    grounded = [r for r in rows if r["expected"] == "grounded"]
    absent = [r for r in rows if r["expected"] == "insufficient"]
    return {
        "provider": runtime["provider"], "model": runtime["model"], "documents": loaded,
        "summary": {
            "passed": sum(r["pass"] for r in rows), "total": len(rows),
            "grounded_passed": sum(r["pass"] for r in grounded), "grounded": len(grounded),
            "abstentions_passed": sum(r["pass"] for r in absent), "abstentions": len(absent),
        },
        "results": rows,
    }


def write_sheet(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({**row, "citations": "\n".join(row["citations"]), "reasons": "; ".join(row["reasons"]),
                             "supported_by_quotes": "", "reviewer_notes": ""})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--documents", type=Path, required=True, help="Folder with PDF, TXT or MD files")
    parser.add_argument("--questions", type=Path, required=True)
    parser.add_argument("--provider", choices=("ollama", "extractive"), default="ollama")
    parser.add_argument("--output", type=Path, required=True, help="Report JSON; a .csv review sheet is written next to it")
    args = parser.parse_args()
    files = sorted(p for p in args.documents.iterdir() if p.is_file() and p.suffix.lower() in EXTENSIONS)
    if not files:
        raise SystemExit("No PDF, TXT or MD files found")
    questions = load_questions(args.questions)
    with local_application(args.provider) as (origin, password, _settings):
        result = run(origin, password, files, questions)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    write_sheet(args.output.with_suffix(".csv"), result["results"])
    print(json.dumps({"documents": result["documents"], **result["summary"]}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
