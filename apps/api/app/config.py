import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[3]


def local_data_dir() -> Path:
    if os.name == "nt":
        base = Path(os.getenv("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.getenv("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / "KnowledgeHubAI"


def load_env() -> None:
    file = ROOT / ".env"
    if file.is_file():
        for line in file.read_text(encoding="utf-8-sig").splitlines():
            key, separator, value = line.strip().partition("=")
            if separator and key.isidentifier():
                os.environ.setdefault(key, value.strip().strip('"').strip("'"))


load_env()


@dataclass(frozen=True)
class Settings:
    database_url: str = field(default_factory=lambda: os.getenv("DATABASE_URL", ""))
    data_dir: Path = field(default_factory=lambda: Path(os.getenv("DATA_DIR", local_data_dir())))
    web_dir: Path = field(default_factory=lambda: Path(os.getenv("WEB_DIR", ROOT / "apps/web/out")))
    origin: str = field(default_factory=lambda: os.getenv("APP_ORIGIN", "http://127.0.0.1:8000"))
    provider: str = field(default_factory=lambda: os.getenv("KH_PROVIDER", "extractive"))
    ollama_url: str = field(default_factory=lambda: os.getenv(
        "OLLAMA_BASE_URL", "http://127.0.0.1:11434"
    ))
    model: str = field(default_factory=lambda: os.getenv("MODEL_TAG", "qwen3.5:9b"))
    embedding: str = field(default_factory=lambda: os.getenv("EMBED_MODEL", "qwen3-embedding:0.6b-q8_0"))
    context: int = field(default_factory=lambda: int(os.getenv("MAX_CONTEXT", "8192")))
    file_limit: int = field(default_factory=lambda: int(os.getenv("MAX_FILE_MB", "20")) * 1024**2)
    workspace_limit: int = field(default_factory=lambda: int(os.getenv("MAX_WORKSPACE_MB", "512")) * 1024**2)
    queued_limit: int = 24
    lease_seconds: int = 30
    inline_worker: bool = False

    def __post_init__(self) -> None:
        if self.provider not in {"extractive", "ollama"}:
            raise ValueError("KH_PROVIDER must be extractive or ollama")
        if not 4096 <= self.context <= 8192 or not 0 < self.file_limit <= self.workspace_limit:
            raise ValueError("Invalid context or upload limits")
        origin = urlsplit(self.origin)
        if origin.scheme not in {"http", "https"} or not origin.hostname or origin.path:
            raise ValueError("APP_ORIGIN must be a bare HTTP origin")
        ollama = urlsplit(self.ollama_url)
        local_hosts = {"localhost", "127.0.0.1", "::1", "host.docker.internal"}
        if ollama.scheme != "http" or ollama.hostname not in local_hosts or (
            ollama.username or ollama.password or ollama.path not in ("", "/")
            or ollama.query or ollama.fragment
        ):
            raise ValueError("OLLAMA_BASE_URL must identify a local Ollama endpoint")
