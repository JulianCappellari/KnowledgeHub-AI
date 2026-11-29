import math
import sqlite3
import struct
from contextlib import contextmanager
from pathlib import Path

from .config import ROOT, Settings


def cosine_distance(left: bytes, right: bytes) -> float:
    # Both providers write normalized vectors. Float32 roundoff is negligible.
    a = struct.unpack(f"<{len(left) // 4}f", left)
    b = struct.unpack(f"<{len(right) // 4}f", right)
    return 1 - math.sumprod(a, b)


class Connection:
    def __init__(self, raw, postgres: bool):
        self.raw = raw
        self.postgres = postgres

    def execute(self, statement: str, params=()):
        return self.raw.execute(statement.replace("?", "%s") if self.postgres else statement, params)

    def many(self, statement: str, rows) -> None:
        cursor = self.raw.cursor()
        try:
            cursor.executemany(statement.replace("?", "%s") if self.postgres else statement, rows)
        finally:
            cursor.close()

    def one(self, statement: str, params=()):
        return self.execute(statement, params).fetchone()

    def all(self, statement: str, params=()):
        return self.execute(statement, params).fetchall()


class Database:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.postgres = bool(settings.database_url)
        self.path = settings.data_dir / "knowledgehub.sqlite3"

    def connect(self):
        if self.postgres:
            import psycopg
            from psycopg.rows import dict_row

            return psycopg.connect(self.settings.database_url, row_factory=dict_row, connect_timeout=5)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        raw = sqlite3.connect(self.path, timeout=12, isolation_level=None)
        raw.row_factory = sqlite3.Row
        raw.execute("PRAGMA foreign_keys=ON")
        raw.execute("PRAGMA secure_delete=ON")
        raw.create_function("cosine_distance", 2, cosine_distance, deterministic=True)
        return raw

    @contextmanager
    def tx(self, write: bool = False):
        raw = self.connect()
        cx = Connection(raw, self.postgres)
        try:
            if self.postgres:
                if write:
                    cx.execute("SELECT pg_advisory_xact_lock(452361781)")
                else:
                    cx.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            else:
                cx.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield cx
            raw.commit()
        except BaseException:
            raw.rollback()
            raise
        finally:
            raw.close()

    def migrate(self, directory: Path = ROOT / "migrations") -> None:
        if not self.postgres:
            raw = self.connect()
            try:
                raw.execute("PRAGMA journal_mode=WAL")
            finally:
                raw.close()
        dialect = "postgres" if self.postgres else "sqlite"
        with self.tx(write=True) as cx:
            cx.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY)")
            if self.postgres:
                cx.execute("CREATE EXTENSION IF NOT EXISTS vector")
            applied = {row["version"] for row in cx.all("SELECT version FROM schema_migrations")}
            for file in sorted(directory.glob("*.sql")):
                if file.stem.endswith(("_postgres_search", "_sqlite_search")) and (
                    not file.stem.endswith(f"_{dialect}_search")
                ):
                    continue
                version = int(file.name.split("_", 1)[0])
                if version in applied:
                    continue
                sql = file.read_text(encoding="utf-8").replace(
                    "__VECTOR__", "vector" if self.postgres else "TEXT"
                )
                if self.postgres:
                    cx.raw.execute(sql, prepare=False)
                else:
                    statement = ""
                    for line in sql.splitlines(keepends=True):
                        statement += line
                        if sqlite3.complete_statement(statement):
                            cx.execute(statement)
                            statement = ""
                    if statement.strip():
                        raise RuntimeError("Incomplete SQLite migration")
                cx.execute("INSERT INTO schema_migrations VALUES (?)", (version,))
