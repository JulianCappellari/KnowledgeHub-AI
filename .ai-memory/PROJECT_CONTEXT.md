# KnowledgeHub AI — verified project context

Memory schema: 2.0

Local-first document retrieval and cited answers, Spanish UI. Source specification: KnowledgeHub_AI_Especificacion.md. Product and execution evidence: docs/PRODUCT.md, docs/EXECUTION_EVIDENCE.json, docs/EVALUATION.md. Git repository (branch main) since release v1.1.0 on 2026-11-29.

## Entry points and boundaries

- Windows: scripts/start.ps1 (-Demo -Ollama), user provisions a local administrator interactively. SQLite default is LocalAppData/KnowledgeHubAI. Native CLI runs API and worker as separate processes.
- Compose: infra/compose.yaml, PostgreSQL 17 + pgvector 0.8.7, localhost API/static Next export, isolated worker. The Docker database volume is separate from native SQLite.
- API: apps/api/app/main.py, versioned /v1 and OpenAPI JSON, generated UI inputs in apps/web/lib/generated-api.ts. Workspaces, documents, search, chat, jobs, audits and evaluations.
- Domain: access.py performs role/ownership enforcement. documents.py validates uploads and governs versioning. worker.py owns durable job leases, extraction, publication and final answers. retrieval.py applies workspace + RBAC filters before RRF. providers.py validates structured cited output.
- Persistence: migrations/001_core.sql through 003_answer_sources.sql. Local transactional publication, per-version model digest, page offsets, original files in database. Withdrawals purge current derived rows and invalidate dependent answer contents.
- UX: apps/web/app/knowledge-hub.tsx and workspace-* modules. Product-mode forest/ivory palette, CSS folio and Lucide. Evidence navigation opens pages and highlights exact spans.
- Model: Qwen3.5 9B Q4_K_M and Qwen3 Embedding 0.6B Q8 on Ollama plus an explicitly labelled extractive provider. Both models verified locally.
- Verification: 12 Python checks on each store; 6 Playwright checks plus separate walkthrough. Builds, Ruff, tsc, native/Compose HTTP, SQLite/PostgreSQL restores and dependency scans passed. Metrics and limitations in docs/EVALUATION.md.
- Current handoff: handoffs/LATEST_HANDOFF.md. Active task: ACTIVE_TASK.md.

- 2026-11-27 operational acceptance: docs/ACEPTACION_OPERATIVA.md. Core controls pass, generative quality gate fails for hidden policy conflicts and unsupported assumptions. Runtime long-tail observed. See latest handoff.
- 2026-11-29 (T-20261129-001, release v1.1.0): conflict notices, engine-independent evidence order, verified follow-ups, rag-v2.1. All spec section-10 targets met; matrix SQLite 32/32, PostgreSQL 31/32. Git repository created. See latest handoff.
