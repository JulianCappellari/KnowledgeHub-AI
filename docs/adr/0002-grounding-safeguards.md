# ADR 0002 · Grounding safeguards outside the model

Status: accepted · 2026-11-29

## Context

The 27 November acceptance run showed three failures that citation validation cannot catch. The model picked one of two equally current sources without saying they disagreed, it inferred rules that no document states, and it could not resolve follow-up questions. Measurement also showed that Qwen3.5 9B is sensitive to the order of the evidence, and that order differed between SQLite (BM25) and PostgreSQL (`ts_rank_cd`).

## Decisions

1. **Conflicts are detected by the server, not by the model.** `apps/api/app/conflicts.py` compares each cited statement with the statements of the other authorized documents supplied to the model. A conflict is the same rule (term Jaccard ≥ 0.6 and at least four shared terms) with different figures, or with a different capitalized body or role substituted in the same place. The other passage is cited and a notice is stored in `messages.notice` (migration 004). The interface shows it as a separate callout. It is deterministic and works in extractive mode too.
2. **Prompt `rag-v2.x`** adds an internal `scope_check` field generated before the answer and never stored. It also adds abstention rules for a different category or condition, for permissions or prohibitions that would have to be inferred, and for undocumented counting rules. Four variants were measured on both engines' evidence orders (62 generations each). The current wording produced the fewest wrong outcomes, and its remaining errors are over-abstentions.
3. **Evidence order is engine-independent.** After hybrid retrieval and fusion, the selected chunks are ordered by cosine similarity between the query embedding and the stored chunk embeddings (`retrieval.by_similarity`). On the same probe this gave 1 wrong outcome in 62, against 2 for rank order and 4 for document/page order.
4. **Follow-ups.** An elliptical question is also searched together with the previous question. The model receives up to two earlier questions. Each earlier answer is included only while it is still grounded and every one of its citations remains accessible to the same user, so withdrawn or revoked content is never re-exposed.

## Consequences

- Conflict detection only finds structured disagreements: figures, or a named body swapped in otherwise equal wording. Contradictions phrased differently still depend on the model and the reader.
- Prompts remain versioned files. Any change requires re-running `scripts/evaluate.py`, the acceptance matrix on both engines and a new support review sample.
- A model reload costs about 14 s on the reference workstation when VRAM is shared with desktop applications at 8,192 tokens of context. See docs/OPERATIONS.md.
