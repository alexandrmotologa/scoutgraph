# Architecture

`scoutgraph` is a parallel deep-research multi-agent system built with Python 3.12, FastAPI, LangGraph, PostgreSQL (`pgvector` and `tsvector`), and Next.js 15.

## Component Boundaries

1. **Web Workbench (`src/`)**
   - Next.js App Router interface with three routes: `/` (research tree, steering controls, interactive brief, and source reader), `/citations` (bipartite claim-to-source matrix with Markdown, CSV, and printable A4 memo export), and `/sources` (seeded dossiers plus custom Markdown/TXT upload and optional guarded URL fetch).
   - Consumes REST and Server-Sent Events endpoints under `/api/*` using a typed client in `src/lib/`.
   - Renders all brief prose, quotes, and uploaded content strictly as plain React text nodes with zero raw HTML injection.

2. **Research Backend (`scoutgraph/`, `api/index.py`)**
   - `config.py`: Bounds, thresholds, CORS settings, and environment parsing.
   - `embeddings.py`: Deterministic 384-dimensional feature-hashing embeddings with L2 normalization so retrieval works identically with or without external API keys.
   - `planner.py`: Decomposes a research question into 3 to 5 distinct angles with targeted search queries.
   - `workers.py`: Executes each branch in an isolated buffer, writes full retrieved chunks to the artifact store, and returns only compressed evidence cards (`claim`, `confidence`, `source_doc_id`, `chunk_id`, `verbatim_quote <= 240 chars`).
   - `verifier.py`: Splits synthesized prose into sentences, links each sentence to supporting evidence cards, checks entity overlap and exact numeric parity, classifies sentences as `VERIFIED`, `PARTIAL`, or `PRUNED`, and builds the bipartite citation graph JSON.
   - `graph.py`: Orchestrates the LangGraph `StateGraph` using `Send("research_worker", subtask)` fan-out, fan-in aggregation, synthesis (with optional LLM enhancement and deterministic fallback), and claim verification.
   - `storage.py`: Dual persistence backend supporting Supabase PostgREST (`pgvector` HNSW + `tsvector` GIN) and automatic local SQLite WAL fallback.
   - `seed.py`: Multi-domain engineering, GDPR, cost, latency, security, and architecture dossiers seeded per workspace on first access.
   - `server.py`: FastAPI REST API, Server-Sent Events streaming, mid-flight cancel/inject mutations, SSRF-guarded optional URL import, structured JSON logging, and fixed-window rate limiting.

3. **Persistence Schema (`scoutgraph_*`)**
   - `scoutgraph_workspaces`: Workspace registry scoped by validated `x-scoutgraph-workspace-id` header.
   - `scoutgraph_sources`: Uploaded and seeded source dossiers with metadata and summary vector/tsvector fields.
   - `scoutgraph_chunks`: Retrievable passages with `vector(384)` HNSW cosine index and `tsvector` GIN index.
   - `scoutgraph_artifacts`: External evidence artifact store holding raw chunk text outside the synthesizer context window.
   - `scoutgraph_runs`: Completed and in-flight research runs with token totals, quarantine ratio, brief claims, and citation edges.
   - `scoutgraph_branches`: Parallel branch state, status (`QUEUED`, `RUNNING`, `COMPLETED`, `NO_EVIDENCE`, `FAILED`, `CANCELLED_BY_USER`), evidence cards, and timing.
   - `scoutgraph_rate_limits`: Fixed-window request counters enforced through the `scoutgraph_consume_rate_limit` RPC.

## Security Guardrails

- **Workspace Isolation**: All Supabase tables enable Row-Level Security using `SECURITY INVOKER` helper functions bound to request headers. Requests without a valid workspace ID return zero rows.
- **Input Bounds**: Questions are limited to 600 characters, injected angles to 300 characters, custom documents to 30,000 characters, and parallel branches to a maximum of 6 per run.
- **SSRF Protection**: Optional URL ingestion is disabled by default (`SCOUTGRAPH_ENABLE_URL_INGEST=false`). When enabled, it requires HTTPS, resolves DNS before connecting, rejects loopback, private, link-local, multicast, reserved, and cloud metadata addresses, disables redirects, and caps responses at 512 KB.
- **No Raw Secrets in Logs**: Structured logging emits event name, run ID, branch ID, status, and numeric metrics without API keys, headers, or full user documents.
- **Security Headers**: Responses include `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `X-Frame-Options: DENY`, `Permissions-Policy`, and a restrictive `Content-Security-Policy`.

## API Endpoints

- `GET /api/health`: Readiness check reporting storage backend mode, LangGraph version, and optional LLM availability.
- `GET /api/presets`: Built-in executive and technical research prompts.
- `GET /api/sources`: Paginated source list for the active workspace.
- `POST /api/sources`: Upload custom Markdown or TXT source material (chunked and indexed immediately).
- `POST /api/sources/import-url`: Optional SSRF-guarded HTTPS document import (returns 403 when disabled).
- `DELETE /api/sources/{source_id}`: Remove a custom source document.
- `GET /api/runs`: Paginated list of research runs for the active workspace.
- `POST /api/runs`: Execute a parallel deep-research run and persist artifacts, branches, claims, and graph edges.
- `POST /api/runs/stream`: Stream live `planner`, `branch_started`, `branch_completed`, `branch_cancelled`, `branch_injected`, `synthesizer`, `verifier`, and `complete` events via SSE.
- `GET /api/runs/{run_id}`: Fetch a complete run including branches, citation edges, and artifact summaries.
- `GET /api/runs/{run_id}/artifacts`: Inspect offloaded raw artifact chunks stored outside the synthesizer context.
- `POST /api/runs/{run_id}/branches/{branch_id}/cancel`: Cancel a branch and re-synthesize from remaining active branches.
- `POST /api/runs/{run_id}/branches/inject`: Inject a custom angle (up to 6 total branches) and incrementally re-synthesize without re-running finished branches.
- `DELETE /api/runs/{run_id}`: Delete a run and its branches and artifacts.
