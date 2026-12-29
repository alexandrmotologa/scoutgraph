<p align="center">
  <img src="docs/images/logo.png?raw=true" alt="scoutgraph Logo" width="130" style="border-radius: 24px;" />
</p>

<h1 align="center">scoutgraph</h1>

<p align="center">
  <a href="https://github.com/alexandrmotologa/scoutgraph/actions/workflows/ci.yml"><img src="https://github.com/alexandrmotologa/scoutgraph/actions/workflows/ci.yml/badge.svg" alt="CI Status" /></a>
  <a href="https://scoutgraph-henna.vercel.app"><img src="https://img.shields.io/badge/demo-live-166534" alt="Live Demo" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-18181B" alt="License MIT" /></a>
  <img src="https://img.shields.io/badge/python-3.12-0E7490" alt="Python 3.12" />
  <img src="https://img.shields.io/badge/LangGraph-Send()-0E7490" alt="LangGraph Send()" />
  <img src="https://img.shields.io/badge/Next.js-15-18181B" alt="Next.js 15" />
</p>

<p align="center">
  Parallel deep-research multi-agent workbench built with Python 3.12, FastAPI, LangGraph (<code>Send()</code> fan-out and fan-in), PostgreSQL (<code>pgvector</code> and <code>tsvector</code>), and Next.js 15.
</p>

<p align="center">
  <a href="https://scoutgraph-henna.vercel.app"><strong>Open Live Demo</strong></a>
</p>

---

`scoutgraph` breaks a multi-part technical or business question into isolated research branches, quarantines raw retrieved documents outside the synthesizer context window, exposes live mid-flight branch steering (cancel or inject new angles), prunes unsupported claims visually, and links every surviving sentence in the brief to its exact verbatim source chunk.

## Live Walkthrough

<p align="center">
  <img src="docs/images/scoutgraph_demo.gif" alt="scoutgraph parallel deep-research demo showing fan-out branches, context quarantine, claim pruning, mid-flight steering, and bipartite citation graph" width="900" />
</p>

## Interface Screenshots

| Parallel Research Desk | Claim Pruning & Sticky Source Reader |
| --- | --- |
| ![Parallel Research Desk](docs/images/scoutgraph_desk.png) | ![Claim Pruning and Sticky Source Reader](docs/images/scoutgraph_pruned.png) |

| Mid-Flight Branch Steering (Cancel & Inject) | Bipartite Claim-to-Source Graph |
| --- | --- |
| ![Mid-Flight Steering](docs/images/scoutgraph_steering.png) | ![Bipartite Citation Graph](docs/images/scoutgraph_citations.png) |

| Seeded & Custom Research Corpus | Mobile View (375px) |
| --- | --- |
| ![Research Corpus](docs/images/scoutgraph_sources.png) | <img src="docs/images/scoutgraph_mobile.png" alt="Mobile Research View" width="260" /> |

## Core Capabilities

- **LangGraph `Send()` Fan-Out / Fan-In**: A planner splits each question into 3 to 5 typed subtasks dispatched in parallel to isolated worker subagents (capped at 6 total branches per run).
- **Context Quarantine Accounting**: Workers persist raw retrieved chunks to an external artifact store (`scoutgraph_artifacts`) and pass back only compact evidence cards (`claim`, `confidence`, `source_doc_id`, `chunk_id`, `verbatim_quote <= 240 chars`). Real token savings are tracked per branch and per run as `1 - (handoff_tokens / raw_tokens)`.
- **Mid-Flight Branch Steering**: Cancel a noisy branch (`CANCELLED_BY_USER`) during streaming or after completion, or inject a custom angle without re-running finished sibling branches. Duplicate angles are rejected with HTTP `409`.
- **Claim-to-Source Verification and Pruning**: Every sentence in the brief is checked against active evidence cards for keyword overlap and exact numeric parity. Sentences are classified as `VERIFIED`, `PARTIAL`, or `PRUNED`. Identical draft statements across branches are deduplicated, pruned claims render in crimson strikethrough, and clean Markdown, CSV, and printable A4 memo exports omit pruned lines.
- **Hybrid Storage with Zero Paid Keys Required**: Works against Supabase PostgreSQL (`pgvector` HNSW cosine search + `tsvector` GIN full-text search with RRF and fail-closed workspace RLS) or local SQLite WAL fallback. Synthesis runs deterministically without API keys; setting `GEMINI_API_KEY` or `OPENAI_API_KEY` optionally refines prose while claim verification stays strictly deterministic.

## Security and Resilience

- IP-scoped fixed-window rate limiting with an in-memory fallback when the database RPC is unavailable, preventing bypass via workspace header rotation.
- Strict input bounds: question max 600 chars, injected angle max 300 chars, uploaded source max 30,000 chars, max 6 branches per run.
- Optional URL ingestion is disabled by default (`SCOUTGRAPH_ENABLE_URL_INGEST=false`). When enabled, it enforces HTTPS, blocks private/loopback/metadata IPs pre-DNS and post-connect, disables redirects, and caps size at 512 KB.
- Strict `Content-Security-Policy`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`, and `Permissions-Policy` headers on all routes.

## Ecosystem Positioning

| Companion Project | Primary Responsibility | Boundary vs `scoutgraph` |
| --- | --- | --- |
| [graphops](https://github.com/alexandrmotologa/graphops) | Sequential LangGraph support and refund supervisor with Postgres checkpointing and `interrupt()` | Single-thread operations workflow; does not perform parallel `Send()` fan-out, context quarantine, or citation graphs |
| [looprag](https://github.com/alexandrmotologa/looprag) | Cyclic Corrective RAG (CRAG) and Self-RAG state machine with linear comparison | Single-query cyclic retrieval loop; does not orchestrate parallel multi-angle subagents with mid-flight steering |
| [multihop](https://github.com/alexandrmotologa/multihop) | SQLite property-graph multi-hop GraphRAG engine | Static entity-graph retrieval; no parallel subagent steering or unsupported-claim pruning |
| [claimguard](https://github.com/alexandrmotologa/claimguard) | Streaming factual claim verification reverse proxy | Linear proxy filter; not a multi-agent research workbench with clickable brief-to-source graph |
| [swarmpulse](https://github.com/alexandrmotologa/swarmpulse) | OTLP proxy detecting deadlocks and loops in external swarms | External observability proxy; does not plan, isolate, or synthesize research briefs |
| [evalarena](https://github.com/alexandrmotologa/evalarena) | Blind pairwise LLM tournament arena | Model preference benchmarking; unrelated to deep-research synthesis |

## Architecture Overview

```text
Next.js 15 Research Workbench (/, /citations, /sources)
  |  REST + Server-Sent Events (/api/*)
  v
FastAPI + LangGraph Harness (scoutgraph/, api/index.py)
  START -> planner (3..5 angles)
        -> Send("research_worker", subtask) fan-out (max 6)
        -> isolated workers (raw chunks offloaded to scoutgraph_artifacts)
        -> synthesizer (distilled evidence cards only)
        -> claim_verifier (VERIFIED / PARTIAL / PRUNED + citation graph)
        -> END
  |
  v
PostgreSQL (pgvector HNSW + tsvector GIN + RLS) or SQLite WAL fallback
```

See [docs/INDEX.md](docs/INDEX.md) for architecture notes, context quarantine formulas, and the database schema.

## Quick Start

### 1. Backend (Python 3.12)

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS / Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn scoutgraph.server:app --reload --port 8000
```

### 2. Frontend (Next.js 15)

```bash
npm install
npm run dev
```

Open `http://localhost:3000`. API calls proxy automatically to `http://127.0.0.1:8000/api/*` in local development.

## Environment Variables

Copy `.env.example` to `.env` if you want to connect Supabase PostgreSQL or an optional LLM provider. Without any keys set, the application runs locally on SQLite WAL with deterministic retrieval, synthesis, and verification.

| Variable | Purpose |
| --- | --- |
| `SUPABASE_URL` | Optional Supabase project URL for PostgreSQL persistence |
| `SUPABASE_ANON_KEY` | Optional publishable or anon key scoped by fail-closed RLS headers |
| `GEMINI_API_KEY` | Optional Gemini key for prose refinement |
| `OPENAI_API_KEY` | Optional OpenAI key for prose refinement |
| `SCOUTGRAPH_SQLITE_PATH` | Optional local SQLite WAL file path |
| `SCOUTGRAPH_ENABLE_URL_INGEST` | Enables optional SSRF-guarded HTTPS document import (`false` by default) |

## Verification and Rollback

```bash
# Backend lint and tests
ruff check scoutgraph api tests
pytest

# Frontend checks and production build
npm run typecheck
npm run lint
npm run build
```

Production deployments on Vercel are immutable and versioned per commit. To roll back a release, promote the previous `READY` deployment in Vercel or revert the target commit on `main` (`git revert <sha> && git push`). Database migrations in `docs/supabase_schema.sql` are additive and idempotent.

## Mascot Identity

`scoutgraph` uses the **Scout Owl** mark because an owl surveys multiple paths silently at once, keeps noise outside its nest, and locks onto verifiable targets.

## License

MIT. See [LICENSE](LICENSE).
