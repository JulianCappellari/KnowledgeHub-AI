import json
import re
import struct
import unicodedata
from collections import defaultdict
from typing import TypedDict, cast

from .db import Connection

STOP = frozenset("""
a al ante bajo cabe con contra cual cuales cuando cuanto cuantos como de del desde donde durante
el ella ellas ellos en entre era esa ese eso esta estas este esto estos fue ha hay hasta la las le
les lo los mas me mi mis muy no nos o para pero por porque que quien quienes se sea segun ser si
sin sobre son su sus te tiene todo tu un una unas uno unos y ya pregunta dime cual es puede pueden
the is are at which what why from that those to it this or for of and with do does by on an as be
am i my our you your was were will how whom who when where about can could should would must
""".split())

VISIBLE = (
    " FROM chunks c JOIN versions v ON v.id=c.version_id "
    "JOIN documents d ON d.active_version_id=v.id AND d.id=v.document_id "
)
ELIGIBLE = (
    "d.workspace_id=? AND d.retired=0 AND v.status='ready' AND "
    "EXISTS (SELECT 1 FROM memberships m WHERE m.workspace_id=d.workspace_id AND m.user_id=? "
    "AND m.role IN ('admin','editor','reader'))"
)
FIELDS = ("c.id,c.version_id,c.page,c.start_offset,c.end_offset,c.text,d.id AS document_id,"
          "d.title,d.category,v.ordinal,v.filename")


class Source(TypedDict):
    id: str
    version_id: str
    document_id: str
    page: int
    start_offset: int
    end_offset: int
    text: str
    title: str
    ordinal: int
    category: str
    filename: str


def terms(text: str) -> list[str]:
    simplified = "".join(
        c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c)
    )
    return [
        token[:-1] if len(token) > 5 and token.endswith("s") else token
        for token in re.findall(r"[a-z0-9]{2,40}", simplified)
        if token not in STOP
    ]


def vector_value(cx: Connection, values: list[float]) -> str | bytes:
    if cx.postgres:
        return json.dumps(values, separators=(",", ":"), allow_nan=False)
    return struct.pack(f"<{len(values)}f", *values)


def lexical(cx: Connection, workspace: str, user: str, tokens: list[str]):
    if not tokens:
        return []
    if cx.postgres:
        query = " | ".join(tokens)
        return cx.all(
            "SELECT c.id, ts_rank_cd(c.terms_vector, to_tsquery('simple',?)) AS relevance"
            + VISIBLE + "WHERE " + ELIGIBLE
            + " AND c.terms_vector @@ to_tsquery('simple',?) ORDER BY relevance DESC,c.id LIMIT 20",
            (query, workspace, user, query),
        )
    return cx.all(
        "SELECT c.id,bm25(chunk_fts) AS relevance" + VISIBLE
        + "JOIN chunk_fts ON chunk_fts.chunk_id=c.id WHERE chunk_fts MATCH ? AND "
        + ELIGIBLE + " ORDER BY relevance,c.id LIMIT 20",
        (" OR ".join(f'"{token}"' for token in tokens), workspace, user),
    )


def semantic(cx: Connection, workspace: str, user: str, model: str, vector: list[float]):
    eligible = (
        "SELECT c.id,e.value" + VISIBLE + "JOIN embeddings e ON e.chunk_id=c.id WHERE "
        + ELIGIBLE + " AND e.model_id=? AND e.dimensions=?"
    )
    distance = "value <=> CAST(? AS vector)" if cx.postgres else "cosine_distance(value,?)"
    return cx.all(
        "WITH eligible AS MATERIALIZED (" + eligible + ") SELECT id," + distance
        + " AS distance FROM eligible ORDER BY distance,id LIMIT 20",
        (workspace, user, model, len(vector), vector_value(cx, vector)),
    )


def get_sources(cx: Connection, workspace: str, user: str, ids: list[str]) -> dict[str, Source]:
    if not ids:
        return {}
    placeholders = ",".join("?" for _ in ids)
    return {
        row["id"]: cast(Source, dict(row)) for row in cx.all(
            "SELECT " + FIELDS + VISIBLE + "WHERE " + ELIGIBLE
            + f" AND c.id IN ({placeholders})", (workspace, user, *ids)
        )
    }


def search(cx: Connection, workspace: str, user: str, question: str,
           model: str, vector: list[float] | None, top_k: int = 6, mode: str = "hybrid") -> list[Source]:
    tokens = list(dict.fromkeys(terms(question)))[:48]
    lists = []
    if mode != "vector":
        lists.append(lexical(cx, workspace, user, tokens))
    if mode != "lexical" and vector and any(vector):
        cutoff = 0.92 if model.startswith("kh-hash") else 0.70
        lists.append([r for r in semantic(cx, workspace, user, model, vector) if r["distance"] <= cutoff])
    scores: dict[str, float] = defaultdict(float)
    for rows in lists:
        for rank, row in enumerate(rows, 1):
            scores[row["id"]] += 1 / (60 + rank)
    ranked = sorted(scores, key=lambda key: (-scores[key], key))[:top_k]
    sources = get_sources(cx, workspace, user, ranked)
    return [sources[key] for key in ranked if key in sources]


def by_similarity(cx: Connection, sources: list[Source], model: str, vector: list[float] | None) -> list[Source]:
    """Order already-authorized sources by cosine similarity to the query embedding.

    Lexical ranks differ between SQLite BM25 and PostgreSQL ts_rank_cd, and the
    generator is sensitive to evidence order. Similarity to the stored embeddings is
    computed the same way on both engines. Sources without a vector keep their rank.
    """
    if len(sources) < 2 or not vector or not any(vector):
        return sources
    ids = [source["id"] for source in sources]
    distance = "e.value <=> CAST(? AS vector)" if cx.postgres else "cosine_distance(e.value,?)"
    rows = cx.all(
        "SELECT e.chunk_id," + distance + " AS distance FROM embeddings e "
        "WHERE e.model_id=? AND e.dimensions=? AND e.chunk_id IN (" + ",".join("?" for _ in ids) + ")",
        (vector_value(cx, vector), model, len(vector), *ids),
    )
    distances = {row["chunk_id"]: float(row["distance"]) for row in rows}
    rank = {key: position for position, key in enumerate(ids)}
    return sorted(sources, key=lambda source: (distances.get(source["id"], 2.0), rank[source["id"]]))
