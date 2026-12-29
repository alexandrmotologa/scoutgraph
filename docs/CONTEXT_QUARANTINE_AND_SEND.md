# Context Quarantine and LangGraph `Send()`

## Why Context Quarantine Matters

In a single-agent research loop, every retrieved passage is appended directly to one shared prompt history. As passage count grows, irrelevant boilerplate crowds out key figures, increases latency, and drives up token cost.

`scoutgraph` separates retrieval storage from synthesis reasoning:

1. Each worker receives one typed `SubTask` (`id`, `angle`, `search_query`).
2. The worker retrieves top matching chunks using hybrid vector and lexical search.
3. Full chunk bodies are written to `scoutgraph_artifacts` (external storage) rather than returned to the parent state.
4. Only compact evidence cards are sent back across the LangGraph fan-in boundary:
   - `id`: Deterministic evidence card identifier
   - `branch_id`: Originating research branch
   - `source_doc_id` and `chunk_id`: Exact passage reference
   - `doc_title` and `domain_tag`: Human-readable attribution
   - `claim`: One distilled factual statement
   - `verbatim_quote`: Substring extracted from the source chunk (max 240 chars)
   - `confidence`: Score in `[0, 1]` derived from hybrid retrieval similarity

## Token Accounting Formula

Token counts use a deterministic word-and-punctuation tokenizer (`estimate_tokens`) rather than arbitrary constants:

- `raw_retrieved_tokens`: Sum of tokens across every raw chunk retrieved by the branch and written to `scoutgraph_artifacts`.
- `handoff_tokens`: Sum of tokens across the compact evidence cards passed from the branch to `synthesizer`.
- `quarantine_ratio`:

```text
quarantine_ratio = 0.0                                          if raw_retrieved_tokens == 0
quarantine_ratio = max(0.0, 1.0 - handoff_tokens / raw_tokens)  otherwise
```

At run level, `run.raw_tokens` and `run.handoff_tokens` sum only active (non-cancelled) branches, and `run.quarantine_ratio` uses the same formula. When a branch is cancelled mid-flight, its raw bloat and handoff cards are excluded from the synthesized brief while sibling branch cards remain intact.

## LangGraph `Send()` Fan-Out / Fan-In

```text
START
  -> planner (creates 3..5 SubTask objects)
  -> route_to_workers -> [Send("research_worker", subtask) for active subtasks]
  -> research_worker (runs in isolated state per branch, appends to reducer)
  -> synthesizer (reads only distilled evidence_cards)
  -> claim_verifier (maps each sentence to cards or marks PRUNED)
  -> END
```

Failure isolation guarantees:

- Hard branch cap: `MAX_SUBTASKS = 6`.
- A branch returning zero chunks above threshold completes with status `NO_EVIDENCE`.
- A branch raising a retrieval error captures its message, records status `FAILED`, and allows sibling branches to finish.

## Mid-Flight Steering Semantics

1. **Cancel Branch (`POST /api/runs/{run_id}/branches/{branch_id}/cancel`)**
   - Marks the target branch `CANCELLED_BY_USER`.
   - For active SSE runs, sets a cooperative cancellation flag checked before returning cards.
   - For completed or in-progress runs, immediately re-runs `synthesizer` and `claim_verifier` over the remaining active branches and persists the updated brief, citation edges, and quarantine totals.

2. **Inject Angle (`POST /api/runs/{run_id}/branches/inject`)**
   - Rejects the request with HTTP `409` if the run already has `6` branches.
   - Executes only the new worker branch in isolation and stores its raw chunks in `scoutgraph_artifacts`.
   - Re-runs `synthesizer` and `claim_verifier` combining existing completed branches with the new branch evidence cards, avoiding redundant work on finished branches.

## Claim Verification and Pruning Rules

Every sentence `s_i` in the draft brief is checked against all active evidence cards:

- Tokenize content words (removing stopwords) and extract numeric literals (preserving decimals, percentages, currencies, and multipliers such as `ms`, `GB`, `x`, `k`).
- Score each candidate card by keyword overlap plus numeric parity.
- Status assignment:
  - `VERIFIED`: Best card overlap `>= 0.50` (or strong key-term overlap backed by exact numeric match) and every numeric literal in `s_i` appears verbatim in the matched evidence cards.
  - `PARTIAL`: Overlap between `0.28` and `0.49`, or numeric mismatch/missing backing for one qualifier in a directional claim.
  - `PRUNED`: Overlap `< 0.28`, or zero matching evidence cards, or unsupported numbers/claims. `PRUNED` sentences remain visible in the Verification Diff with crimson strikethrough and are stripped from clean Markdown, CSV, and printable brief exports.
