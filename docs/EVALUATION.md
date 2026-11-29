# Evaluation and verification

## Current release · prompt `rag-v2.1` · 29 November 2026

All figures below were produced by the code in this repository with Ollama 0.40.16, `qwen3.5:9b` Q4_K_M, `qwen3-embedding:0.6b-q8_0` and `MAX_CONTEXT=4096`. Reports are in `docs/evaluation/*-rag-v2.1*`.

| Specification target (section 10) | Result | Report |
| --- | --- | --- |
| Recall@5 ≥ 0.85 on 60 labeled questions | 1.00 lexical, vector and hybrid | `ollama-full-rag-v2.1.json` |
| Existing and authorized citations = 100% | 100% | same |
| Correct abstention ≥ 0.90 on 20 questions | 1.00 (20/20) | same |
| Cross-workspace leaks = 0 in 30 probes | 0/30 | same |
| Retrieval p95 ≤ 1 s with 10,000 chunks, no generation | 150 ms (median 140 ms) | `retrieval-10000-rag-v2.1.json` |
| Human support review of a sample | 20/20 supported in an AI-assisted first pass; a human reviewer still needs to confirm it | `revision-respaldo-rag-v2.1.csv` |

The operational matrix (32 realistic cases, 24 controls, three repetitions of critical cases) gave **32/32 and 48/48 attempts on SQLite** and **31/32 and 45/48 on PostgreSQL**. The PostgreSQL miss is an over-abstention on C12 in all three repetitions. Abstentions were 15/15 and controls 24/24 on both engines. Details and the design history are in [ACEPTACION_OPERATIVA.md](ACEPTACION_OPERATIVA.md) and [ADR 0002](adr/0002-grounding-safeguards.md).

The support review sample is drawn with a fixed seed from grounded answers only (`scripts/review_sample.py`). Thirteen of its twenty rows come from the synthetic manual, whose answers are mostly literal. Abstentions and conflict notices are measured by the matrices rather than this sample.

## Earlier release · prompt `rag-v1`

The tables below are the original 26 November measurements and are kept for comparison.


A separate [operational acceptance report](ACEPTACION_OPERATIVA.md) covers conflicting policies, unsupported exceptions, role separation and the observed Ollama timeouts.

Synthetic corpus v1 contains ten PDF pages with thirty facts, two questions per fact, twenty unrelated questions and a separate workspace containing a clearly identified decoy. The reference label is the page containing the expected evidence. A hit requires the expected page and the text of the relevant fact in the retrieved chunk.

| Lab result | Extractive | Ollama |
| --- | ---: | ---: |
| Labeled / no evidence | 60 / 20 | 60 / 20 |
| Recall@5, lexical | 100% | 100% |
| Recall@5, vector | 96.7% | 100% |
| Recall@5, hybrid | 100% | 100% |
| Valid citations among cited answers | 100% | 100% |
| Correct abstentions | 20/20 | 20/20 |
| Decoy exposures | 0/30 | 0/30 |
| p95, query embedding and three retrieval modes | 5.14 ms | 153.47 ms |

Ollama 0.40.16 on Windows 11 and RTX 4070 SUPER 12 GB used `qwen3.5:9b` (local digest prefix `56671c2ab938`, Q4_K_M), `qwen3-embedding:0.6b-q8_0` (digest `ac6da0dfba84…`), 8,192 context tokens, a 600-token output cap and prompt `rag-v1` (the corpus runs in this section predate `rag-v2`; see ACEPTACION_OPERATIVA.md for the `rag-v2` acceptance matrix). First content-token p95 was 204 ms over 62 warm generation events in the full run. On the first quick-run generation it was 5.89 s. These provider metrics exclude queuing and the client only presents the verified response.

The 10,000-chunk SQLite test made 30 timed exact hybrid queries after one warm-up. Median retrieval was 228.31 ms and p95 was **403.91 ms**. It exercises SQLite FTS5 and 256-dimensional vectors with one caller. It excludes embedding, generation and network. Each measurement here describes its own workload.

Exports contain the exact inputs, responses and retrieval results. The corpus is synthetic, the questions are intentionally documented, and this is one machine and run per full provider. The isolation probes cycle three decoy query variants across thirty calls. Integration tests independently verify actual workspace ACLs, ownership and permission changes. Citation validity measures linkage and literal quotes. Sample outputs were inspected for consistency with their evidence. A formal human entailment review, three-run variability study, corpus with unseen adversarial or multilingual phrasing, sustained load and memory profiling remain outside the measured gates.

- [Ollama full run](evaluation/ollama-full.json)
- [Ollama quick run](evaluation/ollama-quick.json)
- [Extractive full run](evaluation/extractive-full.json)
- [Exact hybrid retrieval benchmark](evaluation/retrieval-10000.json)
- [Chrome lab results](evaluation/browser-lab.json)
- [Native HTTP and SQLite recovery smoke](evaluation/native-ollama-smoke.json)
- [Compose HTTP smoke](evaluation/compose-smoke.json)

The Compose run started the API, PostgreSQL and worker. A custom-format PostgreSQL dump restored successfully to a fresh database and retained the citation. The native Ollama HTTP run also recovered the citation in a separate SQLite database.

Reproduce from the project root after installing the dependencies:

```powershell
.\.venv\Scripts\python.exe -m scripts.evaluate --full --output .data/extractive.json
.\.venv\Scripts\python.exe -m scripts.evaluate --provider ollama --full --output .data/ollama.json
.\.venv\Scripts\python.exe -m scripts.evaluate --benchmark --output .data/benchmark.json
```

## Functional traceability

| Requirement | Positive and negative evidence |
| --- | --- |
| RF-01 | Workspace and account creation. Reader denied member administration and another workspace's objects. |
| RF-02–03 | PDF upload, SHA-256 duplicate, correct page offsets, wrong signature, corrupt and scanned PDFs. |
| RF-04 | Workers commit complete indexes. Old version stays active after parsing or embedding failure. Pending versions are invisible. |
| RF-05–06 | Exact and vector search, valid citations, absent evidence, model mismatch, cross-space isolation and invalid model citations. |
| RF-07 | Browser opens and marks the precise PDF quote, changes pages, and restores keyboard focus. Invalid page or retired version returns 404. |
| RF-08 | Reindex keeps an active source during processing. Retirement removes data and prevents in-flight publication. Readers cannot retire. |
| RF-09 | Owner history persists across reloads. Non-owner reads and deletes are denied. |
| RF-10–11 | Synthetic report export and metadata-only audit. Readers and non-members are denied evaluation export or audit. |
| RF-12 | Cancellation, rejection of terminal re-cancel, retry, lease recovery and idempotent chunk publication. |

The same Python integration cases run on SQLite and PostgreSQL with pgvector. Playwright tests check the full browser path, authorization UI, source navigation, focus, no overflow at 375/768/1024/1440 and reduced motion. Axe checks sign-in, assistant, library and upload. A lab check records Chrome LCP, CLS and asset transfer. INP in the field and a screen-reader session were not measured.
