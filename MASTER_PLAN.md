# `scoutgraph`: Architecture, Engineering and Vercel Deployment Master Plan

> Parallel Deep-Research Multi-Agent Harness with Context Quarantine, Mid-Flight Branch Steering, Verbatim Claim-to-Source Citation Graph, and Claim Pruning built with Python 3.12, FastAPI, LangGraph (`Send()` Fan-Out / Fan-In), PostgreSQL (`pgvector`), and Next.js.
> Target Positioning: Senior AI Engineer, Multi-Agent / Deep Agents Architect, Python + LangGraph Developer.
> Ecosystem Synergy: Directly implements **Deep Agents architecture** (planning, isolated parallel subagents, external memory offloading, mid-flight steering, and grounded synthesis) with `0%` overlap against sequential support graphs or static retrieval benchmarks.

---

## 1. Executive Summary and Strategic Positioning

### 1.1 Real-World Engineering Problem
Single-agent research assistants fail on multi-part business and technical investigations:
1. **Context Window Saturation (Context Rot):** One agent fetching 20 long documents stuffs raw text into a single message history, degrading synthesis quality and ballooning token bills.
2. **Sequential Slowness:** Investigating 4 independent angles (*pricing*, *security/GDPR*, *integration effort*, *risks*) one after another multiplies wall-clock latency instead of executing isolated branches in parallel.
3. **Unverifiable Executive Briefs:** Generated reports blend real findings with unsupported filler sentences, and users have no interactive way to verify *which exact sentence* came from *which exact source chunk*.
4. **Zero Mid-Flight Control:** Once a deep-research job starts, users cannot cancel a noisy sub-branch or inject a new research question mid-run without restarting from scratch.

### 1.2 Ecosystem Positioning Across Related Public Repositories (`0% Overlap`)

| Companion Project | Primary Responsibility | Clear Boundary vs `scoutgraph` |
| --- | --- | --- |
| [graphops](https://github.com/alexandrmotologa/graphops) | Sequential LangGraph support/refund supervisor with Postgres checkpointing & `interrupt()` | Single-thread support operations workflow; does not perform parallel `Send()` deep-research fan-out, context quarantine, or claim-to-source citation graphs |
| [multihop](https://github.com/alexandrmotologa/multihop) | SQLite property-graph multi-hop GraphRAG engine | Static entity-graph retrieval engine; does not orchestrate parallel subagent branches with live mid-flight steering or unsupported-claim pruning |
| [claimguard](https://github.com/alexandrmotologa/claimguard) | Streaming factual claim verification reverse proxy | Linear proxy filter; not a parallel multi-agent deep-research canvas with clickable brief-to-evidence graph |
| [swarmpulse](https://github.com/alexandrmotologa/swarmpulse) | OTLP proxy detecting deadlocks/loops in external swarms | External observability proxy; does not execute research planning, subagent isolation, or synthesis |
| [evalarena](https://github.com/alexandrmotologa/evalarena) | Blind pairwise LLM model tournament arena | Model benchmarking; unrelated to deep-research synthesis |
| `scoutgraph` (this project) | **Parallel Deep-Research Agent Harness** using LangGraph `Send()` Fan-Out/Fan-In, strict **Context Quarantine** (subagents pass back compressed evidence cards, never raw bloat), live **Mid-Flight Branch Steering** (prune/inject angles), **Claim-Level Verification**, and an interactive **Sentence-to-Source Citation Graph** | Dedicated Deep Agents research workbench |

### 1.3 Portfolio and GitHub Positioning
- **GitHub Metadata Coupling (13 Topics across 4 Dimensions):**
  - *Primary Domain*: `deep-agents`, `multi-agent`, `deep-research`, `langgraph`
  - *Protocols / Formats*: `pgvector`, `postgresql`, `server-sent-events`, `json-schema`
  - *Engineering Patterns*: `fan-out-fan-in`, `context-quarantine`, `citation-verification`, `human-steering`
  - *Stack / Category*: `python`, `fastapi`, `nextjs`
- **90-Second Demo Hook:** Enter a real executive question (*"Evaluate migrating our EU SaaS knowledge base from Pinecone to PostgreSQL `pgvector` across cost, GDPR, latency, and ops risk"*). Watch `planner` split it into **4 parallel isolated sub-agents** via LangGraph `Send()`, stream each sub-agent's **Context Budget Savings** (`raw tokens vs distilled handoff`), **click to cancel or inject a 5th angle mid-flight**, watch `verifier` **strike through unsupported claims in crimson**, and click any surviving sentence in the final brief to highlight its exact verbatim source card on the Citation Graph.

---

## 2. System Architecture

```text
+-----------------------------------------------------------------------+
|     Next.js Editorial Deep-Research Workbench (src/app/)              |
|  Parallel Branch Tree + Steering Controls + Interactive Citation View |
+-----------------------------------------------------------------------+
                                   |
                   REST + Server-Sent Events (/api/*)
                                   v
+-----------------------------------------------------------------------+
|     Python 3.12 FastAPI + LangGraph Deep-Agent Harness (scoutgraph/)  |
|                                                                       |
|                        [START] -> [planner]                           |
|                       (emits 3..5 research angles)                    |
|                                   |                                   |
|                    LangGraph Send() Parallel Fan-Out                  |
|            +----------------+-----+-----+----------------+            |
|            v                v           v                v            |
|     [worker: Cost]   [worker: GDPR]  [worker: Perf]  [worker: Ops]    |
|     (isolated ctx)   (isolated ctx)  (isolated ctx)  (steerable!)     |
|            +----------------+-----+-----+----------------+            |
|                                   |                                   |
|                      Offloaded Evidence Cards Only                    |
|                     (raw docs kept outside main ctx)                  |
|                                   v                                   |
|                              [synthesizer]                            |
|                                   |                                   |
|                                   v                                   |
|                          [claim_verifier]                             |
|              (links claim -> verbatim quote OR prunes claim)          |
|                                   |                                   |
|                                   v                                   |
|                 [VERIFIED BRIEF + CITATION GRAPH JSON]                |
+-----------------------------------------------------------------------+
                                   |
                                   v
+-----------------------------------------------------------------------+
|   Supabase Postgres (scoutgraph_* w/ pgvector HNSW & tsvector GIN)    |
|   + SQLite WAL local fallback when offline                            |
+-----------------------------------------------------------------------+
```

---

## 3. Algorithmic, Context Quarantine & Steering Specifications

### 3.1 Context Quarantine Accounting (Real Token Math)
Every subagent executes inside an isolated local message buffer and writes retrieved raw chunks to an external **Evidence Artifact Store** (`scoutgraph_artifacts`).
It hands back to the parent synthesizer ONLY structured distilled findings (`claim`, `confidence`, `source_doc_id`, `chunk_id`, `verbatim_quote <= 240 chars`).
- The system computes real token savings:
  `quarantine_ratio = 1 - (handoff_tokens / raw_retrieved_tokens)`
  (typically `70%..88%` reduction compared to dumping all raw chunks into one monolithic prompt).

### 3.2 LangGraph `Send()` Parallel Fan-Out & Mid-Flight Steering
- `planner` emits 3 to 5 typed `SubTask` objects (`id`, `angle`, `search_query`, `status`).
- Dispatches all active subtasks concurrently via LangGraph `Send("research_worker", subtask)` (capped at `MAX_SUBTASKS = 6` to bound latency and cost).
- **Mid-Flight Steering Actions (Real State Mutations):**
  - **`POST /api/runs/{id}/branches/{branch_id}/cancel`:** Marks branch `CANCELLED_BY_USER`; its output is excluded from final synthesis while healthy branches complete uninterrupted.
  - **`POST /api/runs/{id}/branches/inject`:** Appends a new custom research angle mid-run or triggers a targeted incremental re-synthesis integrating the new evidence card without re-running finished branches.

### 3.3 Claim-to-Source Verification Graph
For every sentence `s_i` inside the synthesized brief:
- Maps `s_i -> [evidence_card_id, ...]` with verification status:
  - **`VERIFIED`:** supported by `>= 1` verbatim evidence quote matching key entities and numbers (`overlap >= 0.50` and numeric match exact).
  - **`PARTIAL`:** directional match but missing explicit backing for one qualifier (shown in amber for review).
  - **`PRUNED`:** unsupported sentence lacking verifiable source evidence (struck through visually in the **Verification Diff** and omitted from the clean exportable Brief).
- Users can click any claim node in the brief to illuminate its exact source chunk, document title, and parent subagent branch.

### 3.4 Storage Schema (`scoutgraph_*` & SQLite Fallback)
- `scoutgraph_sources` (`id`, `workspace_id`, `title`, `domain_tag`, `published_date`, `content`, `embedding vector(384)`, `tsv tsvector`) seeded with rich multi-domain engineering, security, GDPR, pricing, and architecture dossiers (plus user upload).
- `scoutgraph_runs` (`run_id`, `workspace_id`, `question`, `status`, `raw_tokens`, `handoff_tokens`, `quarantine_ratio`, `brief_claims jsonb`, `citation_edges jsonb`, `created_at`)
- `scoutgraph_branches` (`id`, `run_id`, `angle`, `query`, `status`, `raw_tokens`, `handoff_tokens`, `evidence_cards jsonb`, `latency_ms`)
- `scoutgraph_rate_limits` + RPC `scoutgraph_consume_rate_limit`

### 3.5 Edge Cases & Security Guardrails
1. **Branch Cap & Failure Isolation:** Max `6` branches per run; if one branch finds zero sources or times out, it reports `NO_EVIDENCE` without crashing sibling branches.
2. **No Unchecked Web Scraping SSRF:** Default mode searches the seeded/uploaded PostgreSQL corpus safely. Any optional user-supplied URL ingestion strictly enforces HTTPS, blocks loopback/private/link-local/metadata IPs (post-DNS verified), disables redirects, and caps size (`512 KB`).
3. **Upload & Prompt Bounds:** Question capped at `600` chars; injected angle capped at `300` chars; uploaded source docs capped at `30,000` chars. Plain React text rendering only (zero `dangerouslySetInnerHTML`).
4. **Deterministic Parity:** Works 100% deterministically with zero mandatory paid LLM key; optional `GEMINI_API_KEY` / `OPENAI_API_KEY` enhances synthesis prose while verification and citation linking remain strictly deterministic.

---

## 4. Core Workflows and UI Routes

1. **`/` (Parallel Research Tree & Interactive Brief):**
   - Research question composer + realistic executive/technical presets (`Pinecone vs pgvector EU Migration`, `Build vs Buy AI Support Agent`, `SOC2 & GDPR Readiness for RAG SaaS`).
   - Animated **Fan-Out / Fan-In Research Tree** displaying parallel branch progress, **Context Quarantine token badge** (`-78% context bloat`), and inline **Cancel Branch** / **+ Inject Angle** steering controls.
   - Split **Verified Brief** (clickable sentences; toggle to show/hide `PRUNED` unsupported claims) paired with **Linked Verbatim Source Cards**.
2. **`/citations` (Interactive Claim-to-Source Matrix & Export):**
   - Full bipartite table/graph mapping every brief claim to its supporting quotes, verification status (`Verified`, `Partial`, `Pruned`), and originating branch.
   - Export clean executive brief as **Markdown (`.md`)**, **CSV citation audit**, or printable **A4 Research Memo**.
3. **`/sources` (Research Corpus & Custom Document Upload):**
   - Browse seeded multi-angle dossiers or upload your own Markdown/TXT notes for immediate deep-research synthesis.

---

## 5. UX, Visual Design Identity and Technical Stack

### 5.1 Distinct Visual Identity (Modern Editorial Intelligence Briefing)
- **Genre & Palette:** *Refined Warm-Neutral Editorial Research Desk* on Ivory Slate (`#F7F6F2`), Pure Paper Card (`#FFFFFF`), Crisp Divider (`#E2E0D8`), Deep Charcoal Ink (`#18181B`), Muted Warm Gray (`#52525B`), Research Forest Green (`#166534` verified), Branch Teal (`#0E7490` active parallel), Partial Ochre (`#B45309`), Pruned Crimson (`#BE123C`).
- **Typography:** `Newsreader` (or `Source Serif 4`) for synthesized research brief prose and executive headings, `Inter` for steering controls, `JetBrains Mono` (`tabular-nums`) for token counts, quarantine `%`, and branch timings.
- **Anti-Slop Floor:** Zero gradient text, zero decorative clutter, `white-space: nowrap; flex-shrink: 0` on all buttons/tabs/pills, WCAG 2.1 AA contrast, keyboard-accessible claim highlighting.
- **Distinct Home (`/`) Layout:** Top **Parallel Fan-Out/Fan-In Tree** transitioning smoothly into a **Split Editorial Brief <-> Highlighted Source Card Reader**.

### 5.2 Stack & Vercel Deployment
- **Frontend:** Next.js 15+ (App Router), React 19, TypeScript, Tailwind CSS (`src/`).
- **Backend:** Python 3.12 FastAPI + LangGraph (`Send()`) + Pydantic v2 + Supabase Postgres (`pgvector` + `tsvector`) + SQLite WAL fallback (`scoutgraph/`, `api/index.py`).
- **Vercel Hybrid Routing:** `vercel.json` + `next.config.ts` dev rewrite.

---

## 6. Directory Structure

```text
scoutgraph/
├── api/
│   └── index.py                             # Vercel Python FastAPI ASGI entrypoint
├── scoutgraph/
│   ├── __init__.py
│   ├── config.py                            # Branch limits, thresholds, env config
│   ├── embeddings.py                        # Deterministic 384-dim embeddings
│   ├── planner.py                           # Decomposes question into 3..5 research angles
│   ├── workers.py                           # Isolated context-quarantined search workers
│   ├── verifier.py                          # Claim-to-source linker & unsupported-claim pruner
│   ├── graph.py                             # LangGraph Send() parallel fan-out/fan-in + steering
│   ├── storage.py                           # Supabase Postgres + SQLite WAL persistence
│   ├── seed.py                              # Rich multi-angle technical/business dossiers
│   └── server.py                            # FastAPI REST + SSE + cancel/inject steering routes
├── src/
│   ├── app/                                 # /, /citations, /sources + globals.css + layout.tsx
│   ├── components/                          # FanOutTree, VerifiedBrief, SourceInspector, InjectBranchModal, NavBar
│   └── lib/                                 # Typed API + SSE client, Markdown/CSV/A4 export helpers
├── docs/
│   ├── ARCHITECTURE.md
│   ├── CONTEXT_QUARANTINE_AND_SEND.md
│   ├── supabase_schema.sql
│   └── images/
├── tests/                                   # pytest suite (planner, quarantine math, cancel/inject, verifier, API)
├── pyproject.toml
├── requirements.txt
├── package.json
├── next.config.ts
├── vercel.json
├── .env.example
├── LICENSE
├── README.md
└── MASTER_PLAN.md
```

---

## 7. Implementation and Verification Roadmap

1. **Phase 1: Ecosystem Audit, Docs & Public GitHub Repo**
   - Document `0%` overlap, create public GitHub repo (`About` + 12-14 topics), add `LICENSE`, `.env.example`, `docs/`, and initial `README.md`.
2. **Phase 2: Supabase `pgvector + tsvector` Schema & SQLite Parity**
   - Author `docs/supabase_schema.sql` (`scoutgraph_*` tables, HNSW + GIN indexes, RLS, rate-limit RPC) + SQLite parity.
3. **Phase 3: Python Deep-Agent Engine (`scoutgraph/`, `api/`, `tests/`)**
   - Implement angle planner, isolated `Send()` workers with real token quarantine accounting, mid-flight cancel/inject mutations, claim verifier/pruner, SSE streaming, and full `pytest` + `ruff` suite.
4. **Phase 4: Next.js Editorial Research UI (`src/`)**
   - Build `/`, `/citations`, `/sources` with animated fan-out/fan-in tree, clickable claim-to-source linking, steering controls, custom uploads, and MD/CSV/A4 export.
5. **Phase 5: Automated QA, Vercel Live Deployment & Responsive/A11y Audit**
   - Verify `pytest`, `ruff`, `tsc --noEmit`, `eslint .`, `next build`, deploy to Vercel, test live parallel runs + steering + claim pruning, and run 6-viewport Playwright + accessibility checks.
6. **Phase 6 (Deferred to Final Stage): Branding, Screenshots & Demo GIF**
   - Logo, live screenshots, and `docs/images/scoutgraph_demo.gif` deferred until the final stage.
