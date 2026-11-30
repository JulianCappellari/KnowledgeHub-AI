# Latest handoff

Release v1.1.0 (tag) in Git branch main. Start with ../../docs/EVALUATION.md (current release section), ../../docs/ACEPTACION_OPERATIVA.md ("Versión vigente") and ../../docs/adr/0002-grounding-safeguards.md.

- Verify: ruff; pytest; scripts/test-postgres.ps1; npm --prefix apps/web run build/typecheck; Playwright from apps/web (running with --prefix from root fails to find config); scripts/accept-postgres.ps1 for the PG matrix.
- Prompt rag-v2.1 is current; rag-v1/v2 kept for history. Any prompt or retrieval change: rerun scripts/evaluate.py --full, both matrices and scripts/review_sample.py.
- Evidence ordering: budget is applied on fused rank FIRST, then retrieval.by_similarity orders the selected chunks. Do not invert (measured regression).
- Shell gotcha on this machine: heredocs/sed can turn "\a" or "\b" into control characters in written files. Use the Edit tool for backslashes and scan for bytes < 32.
- Remote: origin = github.com/JulianCappellari/KnowledgeHub-AI (public). main and tag v1.1.0 pushed 2026-11-30; CI "Verify" started on 15d23fc.
- Pending for the user: human sign-off on the review CSV; run scripts/evaluate_corpus.py on real authorized documents.
- 2026-11-30 portfolio session: demo instance at .data/demo-instance (DATA_DIR override; credentials file there, git-ignored). Found and fixed two bugs while seeding a richer corpus: follow-up retrieval was crowded out by look-alike noise (now searches only previous turn + question; regression test added), and "(evidence ID: n)" with colon was not stripped. 22 pytest pass. Portfolio screenshots in docs/screenshots/portfolio/. Committed and pushed.
