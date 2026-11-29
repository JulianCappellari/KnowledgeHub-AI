import hashlib
import re
import secrets
import time
from uuid import uuid4

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from .db import Connection, Database
from .errors import Problem, missing

READ = frozenset({"admin", "editor", "reader"})
EDIT = frozenset({"admin", "editor"})
ADMIN = frozenset({"admin"})
AUDIT = frozenset({"admin", "auditor"})
ALL = READ | AUDIT
COOKIE = "kh_session"
SESSION_SECONDS = 12 * 3600

_passwords = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)
_dummy_hash = _passwords.hash(secrets.token_hex(32))


def uid() -> str:
    return str(uuid4())


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def username(value: str) -> str:
    name = value.strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{2,39}", name):
        raise Problem(422, "invalid_username", "Usá de 3 a 40 letras, números, puntos o guiones.")
    return name


def new_account(cx: Connection, name: str, password: str, operator: bool = False) -> dict:
    name = username(name)
    if not 12 <= len(password) <= 128:
        raise Problem(422, "invalid_password", "La contraseña debe tener entre 12 y 128 caracteres.")
    if cx.one("SELECT id FROM users WHERE username=?", (name,)):
        raise Problem(409, "account_exists", "Ese nombre de usuario ya existe.")
    user_id = uid()
    cx.execute("INSERT INTO users VALUES (?,?,?,?)", (
        user_id, name, _passwords.hash(password), int(operator)
    ))
    return {"id": user_id, "username": name, "operator": operator}


def login(db: Database, name: str, password: str) -> str:
    name = name.strip().lower()
    key = digest(name)
    now = time.time()
    with db.tx(write=True) as cx:
        cx.execute("DELETE FROM login_limits WHERE expires<=?", (now,))
        for bucket, limit in (("global", 60), (key, 8)):
            row = cx.one("SELECT attempts FROM login_limits WHERE name=?", (bucket,))
            if row and row["attempts"] >= limit:
                raise Problem(429, "login_limit", "Esperá un minuto antes de intentar de nuevo.")
            cx.execute(
                "INSERT INTO login_limits VALUES (?,1,?) ON CONFLICT(name) DO UPDATE "
                "SET attempts=login_limits.attempts+1", (bucket, now + 60)
            )
        account = cx.one("SELECT id,password_hash FROM users WHERE username=?", (name,))
    try:
        valid = _passwords.verify(account["password_hash"] if account else _dummy_hash, password)
    except (VerificationError, InvalidHashError):
        valid = False
    if not account or not valid:
        raise Problem(401, "invalid_credentials", "Revisá tu usuario y contraseña.")
    token = secrets.token_urlsafe(32)
    with db.tx(write=True) as cx:
        cx.execute("DELETE FROM sessions WHERE expires<=?", (now,))
        cx.execute("DELETE FROM login_limits WHERE name=?", (key,))
        cx.execute("INSERT INTO sessions VALUES (?,?,?)", (
            digest(token), account["id"], now + SESSION_SECONDS
        ))
    return token


def actor(cx: Connection, token: str) -> dict:
    row = cx.one(
        "SELECT u.id,u.username,u.operator FROM users u "
        "JOIN sessions s ON s.user_id=u.id WHERE s.token_hash=? AND s.expires>?",
        (digest(token), time.time()),
    ) if len(token) == 43 else None
    if not row:
        raise Problem(401, "signed_out", "Iniciá sesión para continuar.")
    return dict(row)


def require(cx: Connection, workspace: str, user: str, allowed=ALL) -> str:
    row = cx.one("SELECT role FROM memberships WHERE workspace_id=? AND user_id=?", (workspace, user))
    if not row:
        raise missing()
    if row["role"] not in allowed:
        raise Problem(403, "forbidden", "Tu rol en este espacio no permite realizar esta acción.")
    return row["role"]


def audit(cx: Connection, workspace: str, user: str, action: str, target: str) -> None:
    cx.execute("INSERT INTO audit VALUES (?,?,?,?,?,?)", (uid(), workspace, user, action, target, time.time()))


def create_workspace(cx: Connection, user: str, name: str) -> dict:
    workspace = uid()
    now = time.time()
    cx.execute("INSERT INTO workspaces VALUES (?,?,?)", (workspace, name, now))
    cx.execute("INSERT INTO memberships VALUES (?,?,'admin')", (workspace, user))
    audit(cx, workspace, user, "workspace.created", workspace)
    return {"id": workspace, "name": name, "role": "admin", "created": now}


def set_member(cx: Connection, workspace: str, user: str, target: str, role: str | None) -> None:
    require(cx, workspace, user, ADMIN)
    if target == user:
        raise Problem(409, "self_membership", "Otro administrador debe cambiar tu rol.")
    if role is None:
        if not cx.execute(
            "DELETE FROM memberships WHERE workspace_id=? AND user_id=?", (workspace, target)
        ).rowcount:
            raise missing()
    else:
        cx.execute(
            "INSERT INTO memberships VALUES (?,?,?) ON CONFLICT(workspace_id,user_id) "
            "DO UPDATE SET role=excluded.role", (workspace, target, role)
        )
    audit(cx, workspace, user, "membership.removed" if role is None else "membership.updated", target)
