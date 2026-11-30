# Operating KnowledgeHub locally

## Profiles and data

Windows native mode stores the database under `%LOCALAPPDATA%\KnowledgeHubAI`. On Linux it uses `$XDG_DATA_HOME/KnowledgeHubAI` or `~/.local/share/KnowledgeHubAI`. Use `DATA_DIR` to choose another local directory. Compose stores PostgreSQL in the Docker-managed volume. The two profiles maintain independent databases.

The account provisioner creates the first operator. That account can create spaces and invite or create users through Administration. Workspace administrators cannot change their own membership. Editors manage uploads and processing. Readers can query. Auditors can run evaluations and inspect activity without reading document contents. Conversations are private to their creator.

- File limits default to 20 MiB per file, 512 MiB in originals per workspace and 24 pending jobs per workspace.
- Supported files are text PDFs and UTF-8 TXT/MD. For blank or scanned PDFs, supply a text-enabled copy. Limits include 350 pages and 1.2 million extracted characters per file.
- New uploads preserve the active version until the worker commits the new index. Superseded versions remain in storage until document retirement. Retirement removes originals and derived rows and replaces dependent answer bodies in active history.
- Jobs have a 30-second lease and heartbeat. An expired ingestion or chat job can be retried twice. A disconnected browser can reopen its conversation while the job is processing.
- Keep Ollama bound to loopback. Use the native profile if Docker Desktop cannot reach Ollama over `host.docker.internal`. Browser access goes through `http://127.0.0.1:8000` in either profile.
- Reindex the ready version of each document after changing embedding provider or model digest to restore vector retrieval. Text retrieval remains available via the Texto mode.
- Use disk encryption and OS permissions for sensitive originals. Source retirement applies to the live database. Backup and downloaded copies have their own retention.

## Backup and recovery

For SQLite, stop background ingestion if you need a checkpoint after a specific job, then run:

```powershell
.\.venv\Scripts\python.exe -m apps.api.app.cli backup C:/LocalBackups/knowledgehub.sqlite3
```

The parent directory must exist. The command refuses to overwrite existing backups. Keep backups in a protected local directory. To restore, start a separate instance with `DATA_DIR` set to a different directory and place the backup there as `knowledgehub.sqlite3` before starting. Verify users, documents and citations before switching. Copying just the live file while its WAL is active can omit committed data.

For PostgreSQL, the following commands write a custom-format dump inside the container and copy it to the working directory. Move it to a protected directory.

```powershell
docker compose --env-file .env -f infra/compose.yaml exec -T db pg_dump -U knowledgehub -Fc -f /tmp/knowledgehub.dump knowledgehub
docker compose --env-file .env -f infra/compose.yaml cp db:/tmp/knowledgehub.dump ./knowledgehub.dump
```

Restore into a separate Postgres instance with pgvector installed. Backup scheduling, RPO and RTO are deployment responsibilities.

## Observability and incident handling

Structured logs contain request IDs, route templates, results, status, job IDs and timings. Ollama generation logs model, prompt version, tokens and first content-token latency when returned. Documents, passwords, questions and answers are excluded. HTTP responses are private/no-store. Check `/health` for the database and the app's local status indicator for model availability.

If access or consistency checks fail, stop the worker and API, preserve relevant metadata logs, remove affected memberships and repeat the synthetic authorization suite before reopening.

## GPU memory and response time

Generation needs the chat model (`qwen3.5:9b`) and the embedding model (`qwen3-embedding:0.6b-q8_0`) resident together. At `MAX_CONTEXT=8192`, `ollama ps` reports 6.6 GB for the two models. Measured VRAM use rose by about 8 GB once runtime overhead is included, from 2.4 GB to 10.4 GB of the 12 GB reference GPU.

Measured on the reference workstation (RTX 4070 SUPER 12 GB):

| Condition | VRAM in use before loading | First token p50 / p95 | Answer p50 / p95 |
| --- | ---: | ---: | ---: |
| 29 November, many GPU applications open, 8,192 tokens | about 7.5 GB | about 14 s (model reloaded every question) | about 16 s |
| 30 November, GPU applications closed, 8,192 tokens, 62 generations | 2.4 GB | 265 ms / 296 ms | 1.95 s / 2.36 s |

Only the first generation after start-up loads the model (5.9 s on 30 November). The 30 November full reference run took 127 s for 80 questions and met every specification target: `docs/evaluation/ollama-full-rag-v2.1-ctx8192.json`.

Desktop applications such as browsers, game launchers, overlays and Docker Desktop take shared VRAM. When the two models no longer fit, Ollama unloads the 9B model after each question and loads it again.

- Check with `ollama ps` while a question runs. If only the embedding model is listed, the chat model is being swapped.
- Check `nvidia-smi` before starting. With about 8 GB or more free, 8,192 tokens fits. Otherwise close GPU-heavy applications or set `MAX_CONTEXT=4096` in `.env`. All acceptance matrices in docs/ACEPTACION_OPERATIVA.md ran at 4,096.
- The model logs `first_token_ms` for each generation (see Observability). A sustained value above 10 s fails the RNF-02 target and indicates swapping.

## Evaluating your own documents

Use only documents you are authorized to process. Put them in a folder outside the repository and write a questions file as described at the top of `scripts/evaluate_corpus.py`. Then run:

```powershell
.\.venv\Scripts\python.exe -m scripts.evaluate_corpus --documents C:\ruta\documentos --questions C:\ruta\preguntas.json --output .data\corpus.json
```

The run uses a temporary local database that is deleted afterwards. It writes `.data\corpus.json` and a `corpus.csv` review sheet. Fill `supported_by_quotes` and `reviewer_notes` for each answer, then keep the sheet with the report. `.data` is excluded from Git.
