import argparse
import logging
import os
import sqlite3
import subprocess
import sys
from dataclasses import replace
from getpass import getpass
from pathlib import Path

import uvicorn

from .access import create_workspace, new_account
from .config import Settings
from .db import Database
from .errors import Problem
from .fixtures import load_demo
from .main import create_app


def provision(db: Database, allow_existing: bool, demo: bool) -> None:
    with db.tx() as cx:
        existing = cx.one("SELECT username FROM users WHERE operator=1 LIMIT 1")
    if existing:
        if allow_existing:
            return
        raise SystemExit("An operator already exists. Manage workspace accounts in the app.")
    name = input("Usuario inicial [admin]: ").strip() or "admin"
    password = getpass("Contraseña inicial (12 caracteres o más): ")
    if password != getpass("Repetí la contraseña: "):
        raise SystemExit("Las contraseñas son distintas.")
    with db.tx(write=True) as cx:
        if cx.one("SELECT id FROM users WHERE operator=1 LIMIT 1"):
            raise SystemExit("An operator was provisioned by another session.")
        user = new_account(cx, name, password, operator=True)["id"]
        workspace = create_workspace(cx, user, "Centro de conocimiento")["id"]
        if demo:
            load_demo(cx, db.settings, user, workspace)


def backup(db: Database, target: Path) -> None:
    if db.postgres:
        raise SystemExit("Use pg_dump for PostgreSQL. See docs/OPERATIONS.md.")
    if target.resolve() == db.path.resolve():
        raise SystemExit("The backup must differ from the live database.")
    target.touch(mode=0o600, exist_ok=False)
    source = db.connect()
    destination = sqlite3.connect(target)
    try:
        source.backup(destination)
        if destination.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise SystemExit("Backup failed the SQLite integrity check.")
    finally:
        destination.close()
        source.close()


def main() -> None:
    parser = argparse.ArgumentParser(prog="knowledgehub")
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init")
    init.add_argument("--demo", action="store_true")
    init.add_argument("--if-missing", action="store_true")
    serve = commands.add_parser("serve")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--no-worker", action="store_true")
    export = commands.add_parser("backup")
    export.add_argument("target", type=Path)
    arguments = parser.parse_args()
    settings = Settings()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if arguments.command == "serve":
        origin = os.getenv("APP_ORIGIN", f"http://127.0.0.1:{arguments.port}")
        worker = None if arguments.no_worker else subprocess.Popen(
            [sys.executable, "-m", "apps.worker.main"]
        )
        try:
            app = create_app(replace(settings, origin=origin))
            uvicorn.run(app, host="127.0.0.1", port=arguments.port, access_log=False)
        finally:
            if worker is not None and worker.poll() is None:
                worker.terminate()
                try:
                    worker.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    worker.kill()
                    worker.wait()
        return
    db = Database(settings)
    db.migrate()
    try:
        if arguments.command == "init":
            provision(db, arguments.if_missing, arguments.demo)
        else:
            backup(db, arguments.target)
    except Problem as exc:
        raise SystemExit(exc.message) from None


if __name__ == "__main__":
    main()
