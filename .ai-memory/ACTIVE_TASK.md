# Active task

- Task T-20261129-001 / Prompts P-20261129-001, -002, -003
- Agent: Claude Code
- Status: DONE · release v1.1.0 committed and tagged in the new Git repository
- P-003 ("implement all pending items"): notice column (migration 004) + UI callout; named-role conflicts and fixed sentence splitter (ARS 150.000); follow-ups reuse previous answer only while all its citations stay accessible; engine-independent evidence order (budget on fused rank, then cosine order); prompt rag-v2.1 (minimal wording change); scripts/evaluate_corpus.py (own corpus + CSV review sheet); scripts/review_sample.py; demo video re-rendered (11 scenes); conflict screenshot; ADR 0002; OPERATIONS VRAM + own-corpus sections; Git init.
- Results (4,096 ctx): reference eval Recall@5 1.00, citations 100%, abstention 20/20, leaks 0/30, 10k-chunk p95 150 ms. Matrix: SQLite 32/32 (48/48), PostgreSQL 31/32 (C12 over-abstains 3/3). Abstentions 15/15, controls 24/24 both engines.
- Tests: 21 pytest (SQLite and PostgreSQL), 9 Playwright incl. axe on conflict callout, ruff, tsc, build.
- Lessons: sorting evidence before the context budget dropped the best lexical hit (28/32 both engines); a stricter "facts only from current evidence" phrase made the model over-abstain. Both measured and reverted.
- Open: human validation of docs/evaluation/revision-respaldo-rag-v2.1.csv (first pass by Claude); real institutional corpus (needs user's authorized docs); PG C12; VRAM swapping at 8,192 ctx on this desktop.
