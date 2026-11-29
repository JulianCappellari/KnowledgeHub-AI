# Decisions (append-only ADRs)

No decisions recorded yet.
- T-20261126-001: reference Next/FastAPI/PostgreSQL/Ollama architecture with a native SQLite option and packaged extractive mode. See docs/adr/0001-local-architecture.md.
- T-20261129-001: contradictions between current documents are flagged deterministically server-side (not left to the LLM), per spec Annex A "señalar conflicto". Follow-up context sends only earlier user questions, never earlier answers.
- T-20261129-001: kept prompt rag-v2 after measuring 4 variants on both DB orderings; residual errors are over-abstentions, accepted over variants that invented rules. Evidence order stays relevance-ranked (canonical order measured worse).
- T-20261129-001 (P-003): discrepancy notices stored in messages.notice, not in answer text. Evidence order = context budget on fused rank, then cosine similarity (engine-independent). Previous answers enter follow-up context only while every citation remains accessible. Token streaming intentionally not added: answers are shown only after citation verification.
