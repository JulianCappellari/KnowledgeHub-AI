import hashlib
import json
import logging
import math
import re
import time
from collections import Counter
from dataclasses import dataclass
from typing import Protocol

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .config import ROOT, Settings
from .errors import ABSTENTION, ProcessingError
from .retrieval import Source, terms

PROMPT_VERSION = "rag-v2.1"
PROMPT = (ROOT / "prompts" / f"{PROMPT_VERSION}.txt").read_text(encoding="utf-8")
LOG = logging.getLogger("knowledgehub.provider")
DIMENSIONS = 256
KEEP_ALIVE = "10m"


class Reference(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: str = Field(min_length=1, max_length=8)
    quote: str = Field(min_length=12, max_length=950)


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    # Generated first so the model states what is asked and whether it is covered
    # before drafting. It is never shown or stored.
    scope_check: str = Field(max_length=600)
    answer: str = Field(max_length=4200)
    citations: list[Reference] = Field(max_length=8)
    insufficient_evidence: bool


@dataclass(frozen=True)
class Answer:
    text: str
    outcome: str
    citations: tuple[tuple[str, str], ...] = ()
    notice: str = ""


class Provider(Protocol):
    @property
    def model(self) -> str: ...
    def embedding_id(self) -> str: ...
    def embed(self, texts: list[str], *, query: bool = False) -> list[list[float]]: ...
    def generate(self, question: str, sources: list[Source], history: tuple[str, ...] = ()) -> Draft: ...
    def health(self) -> dict: ...


def unanswered() -> Draft:
    return Draft(scope_check="", answer="", citations=[], insufficient_evidence=True)


# Prompt-internal evidence numbers mean nothing to the reader; citations are shown separately.
INTERNAL_ID = re.compile(
    r"\s*\((?:evidence\s+|evidencia\s+)?IDs?\s*:?\s*\d+(?:\s*(?:,|y|and|e)\s*(?:IDs?\s*:?\s*)?\d+)*\)", re.I
)


def validated(draft: Draft, sources: list[Source]) -> Answer:
    if draft.insufficient_evidence:
        return Answer(ABSTENTION, "insufficient")
    answer = INTERNAL_ID.sub("", draft.answer).strip()
    if not answer or not draft.citations:
        return Answer(ABSTENTION, "insufficient")
    evidence = {str(i): source for i, source in enumerate(sources, 1)}
    citations = {}
    for ref in draft.citations:
        source = evidence.get(ref.id)
        quote = ref.quote.strip()
        if not source or len(quote) < 12 or quote not in source["text"]:
            return Answer(ABSTENTION, "insufficient")
        citations.setdefault(source["id"], quote)
    return Answer(answer, "grounded", tuple(citations.items()))


def hash_vector(text: str) -> list[float]:
    vector = [0.0] * DIMENSIONS
    for token, count in Counter(terms(text)).items():
        place = int.from_bytes(hashlib.blake2b(token.encode(), digest_size=4).digest())
        vector[place % DIMENSIONS] += (1 if place & 256 else -1) * (1 + math.log(count))
    norm = math.sqrt(sum(x * x for x in vector))
    return [x / norm for x in vector] if norm else vector


class Extractive:
    model = "extractive-v1"

    def embedding_id(self) -> str:
        return "kh-hash-v1:256"

    def embed(self, texts: list[str], *, query: bool = False) -> list[list[float]]:
        return [hash_vector(text) for text in texts]

    def generate(self, question: str, sources: list[Source], history: tuple[str, ...] = ()) -> Draft:
        query = set(terms(question))
        candidates = []
        for index, source in enumerate(sources, 1):
            for part in re.split(r"(?<=[.!?])\s+|\n+", source["text"]):
                sentence = part.strip()
                if not 24 <= len(sentence) <= 750:
                    continue
                words = set(terms(sentence))
                count = len(query & words)
                if count >= max(1, math.ceil(len(query) * 0.56)):
                    score = count / math.sqrt(max(len(words), 1))
                    candidates.append((score, -index, sentence))
        if candidates and query:
            _, index, sentence = max(candidates)
            return Draft(scope_check="extractive", answer=sentence,
                         citations=[Reference(id=str(-index), quote=sentence)], insufficient_evidence=False)
        return unanswered()

    def health(self) -> dict:
        return {"available": True, "provider": "extractive", "model": self.model,
                "embedding": self.embedding_id()}


class Ollama:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.model = settings.model
        self.client = httpx.Client(base_url=settings.ollama_url.rstrip("/"), trust_env=False,
                                   timeout=httpx.Timeout(100, connect=3.0), follow_redirects=False)

    def _request(self, endpoint: str, data: dict | None = None) -> dict:
        try:
            response = self.client.post(endpoint, json=data) if data is not None else self.client.get(
                endpoint, timeout=4.0
            )
            response.raise_for_status()
            value = response.json()
            if not isinstance(value, dict):
                raise ValueError
            return value
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            raise ProcessingError("model_missing" if status == 404 else "model_unavailable",
                                  retryable=status >= 500) from None
        except (httpx.HTTPError, ValueError):
            raise ProcessingError("model_unavailable", retryable=True) from None

    def _tags(self) -> dict:
        return {
            item["name"]: item["digest"] for item in self._request("/api/tags").get("models", [])
            if isinstance(item, dict) and isinstance(item.get("name"), str)
            and isinstance(item.get("digest"), str)
        }

    def embedding_id(self) -> str:
        digest = self._tags().get(self.settings.embedding)
        if not digest:
            raise ProcessingError("model_missing")
        return f"ollama:{self.settings.embedding}@{digest}"

    def embed(self, texts: list[str], *, query: bool = False) -> list[list[float]]:
        if query:
            texts = ["Instruct: Retrieve relevant institutional document passages for the query.\nQuery:" + t
                     for t in texts]
        result = self._request("/api/embed", {
            "model": self.settings.embedding, "input": texts, "truncate": False, "keep_alive": "30s"
        }).get("embeddings")
        if not isinstance(result, list) or len(result) != len(texts) or not result:
            raise ProcessingError("invalid_embedding")
        first = result[0]
        if not isinstance(first, list) or not 1 <= len(first) <= 4096:
            raise ProcessingError("invalid_embedding")
        dimensions = len(first)
        for row in result:
            if not isinstance(row, list) or len(row) != dimensions or any(
                type(x) not in (int, float) or not math.isfinite(x) or abs(x) > 1.001 for x in row
            ):
                raise ProcessingError("invalid_embedding")
        return result

    def generate(self, question: str, sources: list[Source], history: tuple[str, ...] = ()) -> Draft:
        payload: dict = {"question": question}
        if history:
            payload["earlier_turns"] = list(history)
        payload["evidence"] = [
            {"id": str(index), "text": source["text"]}
            for index, source in enumerate(sources, 1)
        ]
        content = json.dumps(payload, ensure_ascii=False)
        request = {
            "model": self.model, "think": False, "stream": True, "keep_alive": KEEP_ALIVE,
            "format": Draft.model_json_schema(),
            "messages": [{"role": "system", "content": PROMPT}, {"role": "user", "content": content}],
            "options": {"temperature": 0, "num_ctx": self.settings.context, "num_predict": 600},
        }
        started = time.monotonic()
        first = None
        parts = []
        size = 0
        final: dict = {}
        try:
            with self.client.stream("POST", "/api/chat", json=request) as response:
                response.raise_for_status()
                for line in response.iter_lines():
                    if time.monotonic() - started > 150 or len(line) > 60_000:
                        raise ProcessingError("model_timeout")
                    if not line:
                        continue
                    item = json.loads(line)
                    piece = item.get("message", {}).get("content", "")
                    if piece:
                        if not isinstance(piece, str):
                            raise ValueError
                        first = first if first is not None else time.monotonic() - started
                        size += len(piece)
                        if size > 18_000:
                            raise ValueError
                        parts.append(piece)
                    if item.get("done"):
                        final = item
                        break
            if not final:
                raise ProcessingError("model_unavailable", retryable=True)
            draft = Draft.model_validate_json("".join(parts))
        except httpx.HTTPStatusError as exc:
            raise ProcessingError("model_missing" if exc.response.status_code == 404 else "model_unavailable",
                                  retryable=exc.response.status_code >= 500) from None
        except httpx.HTTPError:
            raise ProcessingError("model_unavailable", retryable=True) from None
        except (ValidationError, ValueError, TypeError, AttributeError):
            return unanswered()
        LOG.info(json.dumps({
            "event": "generation", "model": self.model, "prompt": PROMPT_VERSION,
            "duration_ms": round((time.monotonic() - started) * 1000),
            "first_token_ms": round(first * 1000) if first is not None else None,
            "prompt_tokens": final.get("prompt_eval_count"), "output_tokens": final.get("eval_count"),
        }))
        return draft

    def health(self) -> dict:
        try:
            tags = self._tags()
            return {"available": self.settings.embedding in tags and self.model in tags,
                    "provider": "ollama", "model": self.model, "embedding": self.settings.embedding}
        except ProcessingError:
            return {"available": False, "provider": "ollama", "model": self.model,
                    "embedding": self.settings.embedding}


def make_provider(settings: Settings) -> Provider:
    return Ollama(settings) if settings.provider == "ollama" else Extractive()
