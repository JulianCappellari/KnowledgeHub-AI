import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path

import httpx

from apps.api.app.access import create_workspace, new_account
from apps.api.app.cli import backup
from apps.api.app.config import ROOT, Settings
from apps.api.app.db import Database
from apps.api.app.fixtures import manual_pdf

TEST_USER = "knowledgehub-smoke"
TEST_PASSWORD = "local-synthetic-test-account"


def smoke(origin: str) -> dict:
    with httpx.Client(base_url=origin, headers={"Origin": origin}, timeout=10, trust_env=False) as client:
        def read(method: str, route: str, **kwargs):
            response = client.request(method, route, **kwargs)
            response.raise_for_status()
            return response.json()

        health = read("GET", "/health")
        read("POST", "/v1/auth/login", json={"username": TEST_USER, "password": TEST_PASSWORD})
        workspace = read("GET", "/v1/workspaces")[0]["id"]
        runtime = read("GET", "/v1/system")
        assert runtime["available"], runtime
        item = read("POST", "/v1/documents", data={"workspace_id": workspace, "title": "Manual sintético"},
                    files={"file": ("manual.pdf", manual_pdf(), "application/pdf")})
        timing = {"ingestion_ms": wait_job(client, item["job_id"])}
        convo = read("POST", "/v1/conversations", json={"workspace_id": workspace})["id"]
        sent = read("POST", f"/v1/conversations/{convo}/messages",
                    json={"question": "¿Quién aprueba las compras menores?"})
        timing["chat_job_ms"] = wait_job(client, sent["job_id"])
        answer = read("GET", f"/v1/conversations/{convo}/messages")["messages"][-1]
        assert answer["outcome"] == "grounded" and "responsable" in answer["content"].lower(), answer
        citation = answer["citations"][0]
        page = read("GET", f"/v1/versions/{citation['version_id']}/pages/{citation['page']}")
        assert citation["page"] == 1 and citation["quote"] in page["text"]
        return {"database": health["database"], "provider": runtime["provider"], "model": runtime["model"],
                "citation_page": citation["page"], "question": "¿Quién aprueba las compras menores?",
                "answer": answer["content"], "source_quote": citation["quote"], **timing}


def wait_job(client: httpx.Client, job: str) -> int:
    start = time.perf_counter()
    while time.perf_counter() - start < 120:
        response = client.get(f"/v1/jobs/{job}")
        response.raise_for_status()
        info = response.json()
        if info["status"] == "succeeded":
            return round((time.perf_counter() - start) * 1000)
        if info["status"] in {"failed", "cancelled"}:
            raise RuntimeError(info["error"])
        time.sleep(0.25)
    raise TimeoutError("Job did not finish within 120 seconds")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", choices=["extractive", "ollama"], default="extractive")
    parser.add_argument("--origin", help="Use a pre-provisioned disposable Compose instance.")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.origin:
        report = smoke(args.origin)
    else:
        base = ROOT / ".data"
        base.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="native-smoke-", dir=base) as work:
            directory = Path(work)
            port = 38123
            origin = f"http://127.0.0.1:{port}"
            settings = replace(Settings(), data_dir=directory, database_url="", origin=origin, provider=args.provider)
            db = Database(settings)
            db.migrate()
            with db.tx(write=True) as cx:
                user = new_account(cx, TEST_USER, TEST_PASSWORD, operator=True)
                create_workspace(cx, user["id"], "Native verification")
            env = {**os.environ, "DATABASE_URL": "", "DATA_DIR": str(directory),
                   "KH_PROVIDER": args.provider, "APP_ORIGIN": origin, "MODEL_TAG": settings.model}
            process = subprocess.Popen(
                [sys.executable, "-m", "apps.api.app.cli", "serve", "--port", str(port)], env=env
            )
            try:
                for _ in range(60):
                    try:
                        if httpx.get(origin + "/health", timeout=0.5, trust_env=False).status_code == 200:
                            break
                    except httpx.HTTPError:
                        pass
                    if process.poll() is not None:
                        raise RuntimeError("Native server quit during startup")
                    time.sleep(0.25)
                report = smoke(origin)
                restored = directory / "restored"
                restored.mkdir()
                copy = Database(replace(settings, data_dir=restored))
                backup(db, copy.path)
                with copy.tx() as cx:
                    assert cx.one("SELECT COUNT(*) AS n FROM citations")["n"] >= 1
                report["sqlite_backup_integrity_and_citations"] = True
            finally:
                if os.name == "nt":
                    # The Windows process tree contains only the isolated smoke server and its worker.
                    subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
                elif process.poll() is None:
                    process.terminate()
                process.wait(timeout=12)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=True))


if __name__ == "__main__":
    main()
