"""Deterministic detection of contradictory statements between current documents.

The model may silently pick one of two equally current sources. Before an answer is
stored, every cited statement is compared with the statements of the other authorized
sources supplied to the model. Two statements from different documents conflict when
they describe the same rule with different figures, or with a different named body or
role in the same place (for example "aprueba Finanzas" against "aprueba Compras").
The conflicting passage is then cited and the answer states the discrepancy explicitly.
"""

import re
from dataclasses import dataclass

from .retrieval import Source, terms

NUMBER = re.compile(r"\d+(?:[.,]\d{3})*(?:[.,]\d+)?")
# A period followed by a non-space character (ARS 150.000, 2.5) does not end a sentence.
SENTENCE = re.compile(r"(?:[^.!?\n]|[.!?](?=[^\s.!?]))+(?:[.!?]+|$)")
DISCREPANCY = re.compile(r"discrep|diferen|contradic|conflict|no coincid|distint|differ|inconsisten", re.I)
MIN_SHARED = 4
MIN_OVERLAP = 0.6


@dataclass(frozen=True)
class Statement:
    source_index: int
    text: str
    words: frozenset[str]
    figures: frozenset[str]
    names: frozenset[str]


@dataclass(frozen=True)
class Conflict:
    cited: Statement
    other: Statement


WORD = re.compile(r"\w+")


def _names(sentence: str) -> frozenset[str]:
    """Capitalized words that are not sentence-initial: proper names of areas, roles or systems."""
    words = WORD.findall(sentence)
    return frozenset(token for word in words[1:] if word[0].isupper() for token in terms(word))


def _figures(text: str) -> frozenset[str]:
    return frozenset(re.sub(r"[.,]", "", value) for value in NUMBER.findall(text))


def statements(text: str, index: int) -> list[Statement]:
    result = []
    for match in SENTENCE.finditer(text):
        sentence = match.group().strip()
        if len(sentence) < 12:
            continue
        words = frozenset(token for token in terms(sentence) if not token.isdigit())
        result.append(Statement(index, sentence, words, _figures(sentence), _names(sentence)))
    return result


def _cited_statements(quote: str, source: Source, index: int) -> list[Statement]:
    text = source["text"]
    start = text.find(quote)
    if start < 0:
        return []
    end = start + len(quote)
    covering = []
    for match in SENTENCE.finditer(text):
        if match.start() < end and match.end() > start:
            covering.extend(statements(match.group(), index))
    return covering


def _contradicts(left: Statement, right: Statement) -> bool:
    shared = left.words & right.words
    union = left.words | right.words
    if len(shared) < MIN_SHARED or len(shared) / len(union) < MIN_OVERLAP:
        return False
    if left.figures and right.figures and left.figures != right.figures:
        return True
    # Same rule, same figures (or none), but one named body replaced by another.
    if left.figures != right.figures:
        return False
    only_left, only_right = left.words - right.words, right.words - left.words
    return bool(only_left and only_right and (
        (only_left & left.names and only_right) or (only_right & right.names and only_left)
    ))


def find_conflicts(citations: tuple[tuple[str, str], ...], sources: list[Source]) -> list[Conflict]:
    by_id = {source["id"]: (index, source) for index, source in enumerate(sources)}
    cited_documents = set()
    cited = []
    for chunk_id, quote in citations:
        if chunk_id in by_id:
            index, source = by_id[chunk_id]
            cited_documents.add(source["document_id"])
            cited.extend(_cited_statements(quote, source, index))
    conflicts: list[Conflict] = []
    seen = set()
    for index, source in enumerate(sources):
        for other in statements(source["text"], index):
            for statement in cited:
                if sources[statement.source_index]["document_id"] == source["document_id"]:
                    continue
                if _contradicts(statement, other) and other.text not in seen:
                    seen.add(other.text)
                    conflicts.append(Conflict(statement, other))
    return conflicts


def describe(conflicts: list[Conflict], sources: list[Source]) -> str:
    lines = ["Atención: las fuentes vigentes de este espacio no coinciden sobre este punto."]
    shown = set()
    for conflict in conflicts:
        for statement in (conflict.cited, conflict.other):
            if statement.text in shown:
                continue
            shown.add(statement.text)
            lines.append(f"- «{sources[statement.source_index]['title']}»: \"{statement.text}\"")
    lines.append("Confirmá con el área responsable cuál prevalece antes de actuar.")
    return "\n".join(lines)
