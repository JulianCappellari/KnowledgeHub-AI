# KnowledgeHub AI

Local document search and cited answers for a person or a small team. Upload a document, ask a question, and open the exact source page, passage and version. The interface is in Spanish.

![KnowledgeHub assistant and source library](docs/screenshots/assistant-1440.png)

[See a two-minute walkthrough](docs/demo.mp4) · [Product and acceptance criteria](docs/PRODUCT.md) · [Operations and recovery](docs/OPERATIONS.md)

## Run on Windows

From the project directory in PowerShell, with Python 3.12+ and Node.js 24 available:

```powershell
.\scripts\start.ps1 -Demo -Ollama
```

The first run installs pinned dependencies, builds the frontend, and asks you to set a local administrator password of at least 12 characters. Open [KnowledgeHub](http://127.0.0.1:8000) and sign in. `-Demo` loads three synthetic documents during first-time setup. An existing workspace can load the same examples from the interface.

With `-Ollama`, start the Ollama desktop app locally and make sure both models appear in `ollama list`. This workstation already has the models used during verification. On another machine, install them once:

```powershell
ollama pull qwen3.5:9b
ollama pull qwen3-embedding:0.6b-q8_0
```

Use `-Demo` without `-Ollama` to start in **Extractive mode**. It searches the same document index and returns matching passages verbatim without model weights or GPU inference. In either mode the first dependency install needs Internet access. Normal processing uses the local machine.

If local script execution is blocked by PowerShell policy, invoke it in a new process with `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\start.ps1 -Demo -Ollama`. Use `-Port 8080` if port 8000 is in use. After changing frontend code or dependency versions, pass `-Rebuild`.

## Docker Compose

Copy `.env.example` to `.env` and set `POSTGRES_PASSWORD` to a new URL-safe random password such as 32 hexadecimal characters. Keep `KH_PROVIDER=extractive` for the self-contained profile or set it to `ollama` if Docker Desktop can reach the host's local Ollama service.

```powershell
docker compose --env-file .env -f infra/compose.yaml up -d --build
docker compose --env-file .env -f infra/compose.yaml exec api python -m apps.api.app.cli init --if-missing --demo
```

Open [the local app](http://127.0.0.1:8000). The native and Compose profiles use separate databases. The Compose database and worker have no published ports. A PostgreSQL URL can also be configured in the native profile.

## Features and architecture

| Layer | Responsibilities |
| --- | --- |
| Next.js / React | Assistant, citations, PDF page text, search, uploads, version controls, workspace access and evaluation exports |
| FastAPI | Local sessions, object authorization, input validation and versioned REST contracts at `/v1/openapi.json` |
| Worker | PDF extraction, chunk offsets, embeddings, atomic publication, durable retry and lease recovery |
| PostgreSQL + pgvector or SQLite | Documents, originals, pages, full-text and vector indexes, memberships, conversations and jobs |
| Ollama or extractive provider | Local embeddings and grounded answers with validated references and abstention |

Search fuses text and vector ranks. The app feeds authorized current sources into the model and verifies cited quotes against those sources. When two current documents state the same rule with different figures, or with a different named area or role, the server cites both and shows a separate discrepancy notice. Follow-up questions such as "¿Y en el segundo caso?" use the previous turn. A previous answer is reused only while its citations are still accessible to the user.

Server-sent events report progress. The validated answer is delivered when its citations have passed the final permission and version checks.

![Discrepancy notice citing two current sources](docs/screenshots/conflict-1440.png)

## Tests and evaluation

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.in
.\.venv\Scripts\python.exe -m ruff check apps scripts tests
.\.venv\Scripts\python.exe -m pytest
.\scripts\test-postgres.ps1
npm --prefix apps/web run build
npm --prefix apps/web run typecheck
npm --prefix apps/web run test:e2e
.\scripts\accept-postgres.ps1
```

The browser suite uses a local Chrome installation. For a bundled runner, install Chromium with Playwright and set `KH_TEST_BROWSER=bundled`. Tests and evaluations use synthetic data. Current results meet every quantitative target in the specification: Recall@5 1.00, 100% valid citations, 20/20 abstentions, 0/30 leaks and a 150 ms p95 over 10,000 chunks. The operational matrix scored 32/32 on SQLite and 31/32 on PostgreSQL. To measure your own authorized documents, run `scripts/evaluate_corpus.py`. It also writes a review sheet; see [Operations](docs/OPERATIONS.md). [Evaluation reports and methodology](docs/EVALUATION.md) include the full 80-question corpus runs and 10,000-chunk retrieval benchmark.

After changing API schemas, run `python -m scripts.export_openapi` and `npm --prefix apps/web run generate:api` to regenerate the TypeScript client input contracts.

## Security and limitations

Argon2id hashes, local session cookies, request-origin checks, workspace membership, conversation ownership and parameterized SQL apply in the backend. The model has no tools or access outside its supplied evidence. Responses can still misinterpret sourced text, so consult the underlying passage before relying on them for institutional decisions. Discrepancy detection covers figures and named areas or roles in otherwise matching wording. Other contradictions depend on the model and the reader. Answers are shown only after their citations are verified, so they are not streamed token by token.

Text-based PDFs are supported. OCR, managed account recovery, SaaS sync and high availability are outside the MVP. Backups and the OS account require normal local access controls. The app requires no paid API, hosting or subscription. Hardware, electricity and disk space are separate costs.

## References

[Architecture decision](docs/adr/0001-local-architecture.md) · [Original specification](KnowledgeHub_AI_Especificacion.md) · [Ollama structured chat API](https://docs.ollama.com/api/chat) · [pgvector](https://github.com/pgvector/pgvector) · [pypdf BSD-3-Clause license](https://pypi.org/project/pypdf/) · [Qwen3.5 generation model](https://ollama.com/library/qwen3.5:9b) · [Qwen3 embeddings](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B)
