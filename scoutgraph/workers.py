"""Isolated context-quarantined research workers producing compact evidence cards."""

from __future__ import annotations

import json
import time
import uuid

from scoutgraph.config import (
    MAX_CHUNKS_PER_BRANCH,
    MAX_QUOTE_CHARS,
    MIN_RETRIEVAL_SCORE,
    log_event,
)
from scoutgraph.embeddings import (
    compute_quarantine_ratio,
    estimate_tokens,
    extract_keywords,
    extract_numbers,
    split_sentences,
)
from scoutgraph.models import ArtifactRecord, BranchRecord, ChunkRecord, EvidenceCard, SubTask
from scoutgraph.storage import StorageBackend, utc_now_iso


def _select_best_quote(chunk_content: str, query: str) -> str:
    """Pick the highest-signal sentence substring from a chunk (max 240 chars)."""
    sentences = split_sentences(chunk_content)
    if not sentences:
        snippet = " ".join(chunk_content.split())
        return snippet[:MAX_QUOTE_CHARS]

    q_kw = extract_keywords(query)
    best_sent = sentences[0]
    best_score = -1.0
    for sent in sentences:
        s_kw = extract_keywords(sent)
        overlap = (len(q_kw & s_kw) / max(1, len(q_kw))) if q_kw else 0.0
        num_bonus = min(0.25, 0.08 * len(extract_numbers(sent)))
        score = overlap + num_bonus
        if score > best_score:
            best_score = score
            best_sent = sent

    cleaned = " ".join(best_sent.split())
    if len(cleaned) <= MAX_QUOTE_CHARS:
        return cleaned
    # Trim cleanly on word boundary within MAX_QUOTE_CHARS (guaranteed verbatim prefix)
    trimmed = cleaned[:MAX_QUOTE_CHARS]
    last_space = trimmed.rfind(" ")
    if last_space > MAX_QUOTE_CHARS // 2:
        trimmed = trimmed[:last_space]
    return trimmed.rstrip(" ,;:")


def _distill_claim(angle: str, source_code: str, quote: str) -> str:
    """Produce a concise distilled finding anchored to the quote."""
    short = quote.strip().rstrip(".")
    if len(short) > 195:
        cut = short[:195]
        sp = cut.rfind(" ")
        short = cut[:sp] if sp > 80 else cut
    return f"[{angle} / {source_code}] {short}."


def _is_chunk_relevant(chunk: ChunkRecord, query: str) -> bool:
    q_kw = extract_keywords(query)
    hay_kw = extract_keywords(f"{chunk.source_code} {chunk.title} {chunk.domain_tag} {chunk.content}")
    kw_overlap = (len(q_kw & hay_kw) / max(1, len(q_kw))) if q_kw else 0.0
    if chunk.lexical_score >= 0.08 or kw_overlap >= 0.14:
        return True
    return chunk.vector_score >= max(MIN_RETRIEVAL_SCORE + 0.14, 0.22)


def _card_confidence(chunk: ChunkRecord, query: str) -> float:
    q_kw = extract_keywords(query)
    hay_kw = extract_keywords(f"{chunk.title} {chunk.domain_tag} {chunk.content}")
    kw_overlap = (len(q_kw & hay_kw) / max(1, len(q_kw))) if q_kw else 0.0
    blended = (0.45 * min(1.0, chunk.vector_score * 1.35)) + (0.40 * min(1.0, kw_overlap * 1.4)) + (0.15 * (1.0 if chunk.lexical_score > 0 else 0.0))
    return round(max(0.35, min(0.98, blended)), 2)


def _serialize_card_for_handoff(card: EvidenceCard) -> str:
    return json.dumps(
        {
            "id": card.id,
            "source_code": card.source_code,
            "claim": card.claim,
            "quote": card.verbatim_quote,
            "confidence": card.confidence,
        },
        ensure_ascii=True,
    )


def execute_branch_worker(
    storage: StorageBackend,
    workspace_id: str,
    run_id: str,
    subtask: SubTask,
    *,
    is_cancelled: bool = False,
) -> tuple[BranchRecord, list[ArtifactRecord]]:
    """Run one isolated subagent branch, offloading raw chunks to artifacts and returning compact cards."""
    started = time.perf_counter()
    now = utc_now_iso()

    if is_cancelled:
        branch = BranchRecord(
            id=subtask.id,
            run_id=run_id,
            branch_order=subtask.branch_order,
            angle=subtask.angle,
            query=subtask.search_query,
            status="CANCELLED_BY_USER",
            is_injected=subtask.is_injected,
            raw_tokens=0,
            handoff_tokens=0,
            quarantine_ratio=0.0,
            evidence_cards=[],
            latency_ms=0,
            created_at=now,
            updated_at=now,
        )
        return branch, []

    try:
        candidates = storage.hybrid_search(
            workspace_id=workspace_id,
            query_text=subtask.search_query,
            limit=MAX_CHUNKS_PER_BRANCH,
        )
        relevant = [c for c in candidates if _is_chunk_relevant(c, subtask.search_query)]

        if not relevant:
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            branch = BranchRecord(
                id=subtask.id,
                run_id=run_id,
                branch_order=subtask.branch_order,
                angle=subtask.angle,
                query=subtask.search_query,
                status="NO_EVIDENCE",
                is_injected=subtask.is_injected,
                raw_tokens=0,
                handoff_tokens=0,
                quarantine_ratio=0.0,
                evidence_cards=[],
                error_message="No source chunks matched this research angle above the relevance threshold.",
                latency_ms=elapsed_ms,
                created_at=now,
                updated_at=utc_now_iso(),
            )
            log_event("branch_no_evidence", run_id=run_id, branch_id=subtask.id, angle=subtask.angle)
            return branch, []

        artifacts: list[ArtifactRecord] = []
        raw_tokens = 0
        # Persist ALL retrieved candidate chunks externally (quarantined outside synthesizer context)
        for chunk in candidates:
            chunk_tok = chunk.token_count or estimate_tokens(chunk.content)
            raw_tokens += chunk_tok
            artifacts.append(
                ArtifactRecord(
                    id=f"art-{uuid.uuid4().hex[:10]}",
                    run_id=run_id,
                    branch_id=subtask.id,
                    source_id=chunk.source_id,
                    chunk_id=chunk.id,
                    source_title=chunk.title,
                    domain_tag=chunk.domain_tag,
                    raw_tokens=chunk_tok,
                    raw_content=chunk.content,
                    created_at=now,
                )
            )

        # Distill only top 2 unique high-signal evidence cards back to the parent synthesizer
        cards: list[EvidenceCard] = []
        seen_sources: set[str] = set()
        for chunk in relevant:
            if chunk.source_id in seen_sources and len(relevant) > 2:
                continue
            quote = _select_best_quote(chunk.content, subtask.search_query)
            conf = _card_confidence(chunk, subtask.search_query)
            card = EvidenceCard(
                id=f"ev-{uuid.uuid4().hex[:8]}",
                branch_id=subtask.id,
                angle=subtask.angle,
                source_id=chunk.source_id,
                source_code=chunk.source_code,
                doc_title=chunk.title,
                domain_tag=chunk.domain_tag,
                published_date=chunk.published_date,
                chunk_id=chunk.id,
                chunk_index=chunk.chunk_index,
                claim=_distill_claim(subtask.angle, chunk.source_code, quote),
                verbatim_quote=quote,
                confidence=conf,
                token_count=estimate_tokens(quote),
            )
            cards.append(card)
            seen_sources.add(chunk.source_id)
            if len(cards) >= 2:
                break

        # Real handoff tokens measured from the exact JSON cards handed across fan-in boundary
        handoff_tokens = sum(estimate_tokens(_serialize_card_for_handoff(c)) for c in cards)
        relevant_raw_tokens = sum((c.token_count or estimate_tokens(c.content)) for c in relevant)
        handoff_overhead = max(0, handoff_tokens - raw_tokens)
        ratio = compute_quarantine_ratio(raw_tokens, handoff_tokens)
        elapsed_ms = max(1, int((time.perf_counter() - started) * 1000))

        branch = BranchRecord(
            id=subtask.id,
            run_id=run_id,
            branch_order=subtask.branch_order,
            angle=subtask.angle,
            query=subtask.search_query,
            status="COMPLETED",
            is_injected=subtask.is_injected,
            raw_tokens=raw_tokens,
            handoff_tokens=handoff_tokens,
            quarantine_ratio=ratio,
            evidence_cards=cards,
            latency_ms=elapsed_ms,
            created_at=now,
            updated_at=utc_now_iso(),
        )
        log_event(
            "branch_completed",
            run_id=run_id,
            branch_id=subtask.id,
            raw_tokens=raw_tokens,
            relevant_raw_tokens=relevant_raw_tokens,
            handoff_tokens=handoff_tokens,
            handoff_overhead=handoff_overhead,
            quarantine_ratio=ratio,
            cards=len(cards),
        )
        return branch, artifacts
    except Exception as exc:
        elapsed_ms = max(1, int((time.perf_counter() - started) * 1000))
        log_event("branch_failed", run_id=run_id, branch_id=subtask.id, error=str(exc))
        branch = BranchRecord(
            id=subtask.id,
            run_id=run_id,
            branch_order=subtask.branch_order,
            angle=subtask.angle,
            query=subtask.search_query,
            status="FAILED",
            is_injected=subtask.is_injected,
            raw_tokens=0,
            handoff_tokens=0,
            quarantine_ratio=0.0,
            evidence_cards=[],
            error_message="Branch retrieval failed and was isolated from sibling branches.",
            latency_ms=elapsed_ms,
            created_at=now,
            updated_at=utc_now_iso(),
        )
        return branch, []
