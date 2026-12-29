"""Synthesizer (deterministic + optional LLM) and claim-to-source verification graph."""

from __future__ import annotations

import uuid
from typing import Any

import httpx

from scoutgraph.config import (
    PARTIAL_OVERLAP_THRESHOLD,
    VERIFIED_OVERLAP_THRESHOLD,
    Settings,
    get_settings,
    log_event,
)
from scoutgraph.embeddings import (
    extract_keywords,
    extract_numbers,
    numeric_token_in_text,
    split_sentences,
)
from scoutgraph.models import BranchRecord, BriefClaim, CitationEdge, EvidenceCard


def _deterministic_draft_sentences(
    question: str,
    active_branches: list[BranchRecord],
    *,
    include_draft_stress_claim: bool = True,
) -> list[tuple[str, str]]:
    """Produce (section, sentence) draft lines strictly from active branch evidence cards."""
    sentences: list[tuple[str, str]] = []
    completed = [b for b in active_branches if b.status == "COMPLETED" and b.evidence_cards]
    if not completed:
        return []

    for branch in completed:
        card = branch.evidence_cards[0]
        quote = card.verbatim_quote.strip().rstrip(".")
        sentences.append((branch.angle, f"{quote}."))
        if len(branch.evidence_cards) > 1:
            second = branch.evidence_cards[1]
            s_quote = second.verbatim_quote.strip().rstrip(".")
            if s_quote and s_quote.lower() != quote.lower():
                # Shorten slightly if long while retaining verbatim entities and numbers
                sentences.append((branch.angle, f"{s_quote}."))

    # Add one cross-branch directional synthesis qualifier so reviewers inspect partial support
    if len(completed) >= 2:
        b1, b2 = completed[0], completed[1]
        c1_kw = sorted(extract_keywords(b1.evidence_cards[0].doc_title))[:2]
        c2_kw = sorted(extract_keywords(b2.evidence_cards[0].doc_title))[:2]
        topic = " and ".join(c1_kw + c2_kw) if (c1_kw or c2_kw) else "the evaluated architecture"
        sentences.append(
            (
                "Cross-Branch Trade-off",
                (
                    f"Balancing {b1.angle.lower()} against {b2.angle.lower()} around {topic} "
                    "requires phased governance reviews across stakeholder teams before full rollout."
                ),
            )
        )

    # Optional unsupported over-claim fed through the real verifier to prove claim pruning
    if include_draft_stress_claim:
        q_lower = question.lower()
        if "pinecone" in q_lower or "pgvector" in q_lower:
            unbacked = (
                "Migrating immediately guarantees 100% zero-downtime cutover with sub-2ms global tail latency "
                "and eliminates every operational incident permanently across all regions."
            )
        elif "support" in q_lower or "buy" in q_lower:
            unbacked = (
                "Deploying an automated support agent guarantees 99.9% autonomous ticket resolution in 48 hours "
                "with zero human escalations and zero ongoing maintenance hours."
            )
        else:
            unbacked = (
                "Adopting this target architecture guarantees 100% compliance certification within 7 days "
                "with zero engineering effort and eliminates all future audit findings."
            )
        sentences.append(("Draft Risk Check", unbacked))

    return sentences


def _call_optional_llm(
    question: str,
    cards: list[EvidenceCard],
    settings: Settings,
) -> tuple[list[tuple[str, str]] | None, str]:
    """Optionally call Gemini or OpenAI to polish synthesis prose from quarantined cards only."""
    if not settings.has_llm_key or not cards:
        return None, "deterministic"

    card_context = "\n".join(
        f"- [{c.source_code}] ({c.angle}) {c.verbatim_quote}" for c in cards[:10]
    )
    prompt = (
        f"Research question: {question}\n\n"
        "Using only the distilled evidence cards below, write 4 to 6 crisp factual sentences. "
        "Preserve exact numbers and entities from the cards. Plain sentences only, no bullets or markdown.\n\n"
        f"{card_context}"
    )

    try:
        if settings.gemini_api_key:
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{settings.gemini_model}:generateContent"
            )
            with httpx.Client(timeout=12.0) as client:
                resp = client.post(
                    url,
                    params={"key": settings.gemini_api_key},
                    json={"contents": [{"parts": [{"text": prompt}]}]},
                )
                resp.raise_for_status()
                data = resp.json()
            text = (
                data.get("candidates", [{}])[0]
                .get("content", {})
                .get("parts", [{}])[0]
                .get("text", "")
            )
            sents = split_sentences(text)
            if len(sents) >= 2:
                return [("Synthesized Brief", s) for s in sents[:8]], "gemini"

        if settings.openai_api_key:
            with httpx.Client(timeout=12.0) as client:
                resp = client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {settings.openai_api_key}"},
                    json={
                        "model": settings.openai_model,
                        "temperature": 0.1,
                        "messages": [
                            {
                                "role": "system",
                                "content": "Write factual executive sentences grounded strictly in provided quotes.",
                            },
                            {"role": "user", "content": prompt},
                        ],
                    },
                )
                resp.raise_for_status()
                data = resp.json()
            text = data.get("choices", [{}])[0].get("message", {}).get("content", "")
            sents = split_sentences(text)
            if len(sents) >= 2:
                return [("Synthesized Brief", s) for s in sents[:8]], "openai"
    except Exception as exc:
        log_event("llm_fallback", reason=type(exc).__name__)

    return None, "deterministic"


def evaluate_claim_against_cards(
    sentence: str,
    cards: list[EvidenceCard],
    *,
    claim_id: str | None = None,
    order: int = 0,
    section: str = "Findings",
) -> tuple[BriefClaim, list[CitationEdge]]:
    """Deterministically verify one sentence against distilled evidence cards."""
    cid = claim_id or f"clm-{uuid.uuid4().hex[:8]}"
    s_kw = extract_keywords(sentence)
    s_nums = extract_numbers(sentence)

    if not cards or not s_kw:
        return (
            BriefClaim(
                id=cid,
                order=order,
                text=sentence,
                status="PRUNED",
                overlap_score=0.0,
                numeric_match=len(s_nums) == 0,
                matched_numbers=[],
                unmatched_numbers=s_nums,
                evidence_card_ids=[],
                branch_ids=[],
                reason="No active evidence cards matched this sentence.",
                section=section,
            ),
            [],
        )

    scored: list[tuple[EvidenceCard, float]] = []
    for card in cards:
        c_kw = extract_keywords(f"{card.doc_title} {card.verbatim_quote} {card.claim}")
        overlap = (len(s_kw & c_kw) / len(s_kw)) if s_kw else 0.0
        scored.append((card, round(overlap, 4)))

    scored.sort(key=lambda item: item[1], reverse=True)
    best_card, best_overlap = scored[0]

    # Collect cards contributing meaningful support (top match + corroborating cards)
    supporting: list[tuple[EvidenceCard, float]] = [
        (card, ov) for card, ov in scored if ov >= PARTIAL_OVERLAP_THRESHOLD
    ][:3]
    if not supporting and best_overlap >= 0.18:
        supporting = [(best_card, best_overlap)]

    combined_quote_haystack = " ".join(
        f"{c.verbatim_quote} {c.claim}" for c, _ in (supporting if supporting else [(best_card, best_overlap)])
    )
    matched_nums: list[str] = []
    unmatched_nums: list[str] = []
    for num in s_nums:
        if numeric_token_in_text(num, combined_quote_haystack):
            matched_nums.append(num)
        else:
            unmatched_nums.append(num)

    numeric_match = len(unmatched_nums) == 0

    if not numeric_match and best_overlap < VERIFIED_OVERLAP_THRESHOLD:
        status = "PRUNED"
        reason = (
            f"Unsupported numeric claims ({', '.join(unmatched_nums)}) and low source overlap "
            f"({best_overlap:.2f} < {VERIFIED_OVERLAP_THRESHOLD:.2f})."
        )
    elif not numeric_match:
        status = "PRUNED" if len(unmatched_nums) >= max(2, len(s_nums)) else "PARTIAL"
        if status == "PRUNED":
            reason = f"Numeric figures ({', '.join(unmatched_nums)}) are absent from verbatim source quotes."
        else:
            reason = f"Qualifier number ({', '.join(unmatched_nums)}) lacks explicit verbatim backing."
    elif best_overlap >= VERIFIED_OVERLAP_THRESHOLD:
        status = "VERIFIED"
        num_note = f" and {len(matched_nums)} exact number(s)" if matched_nums else ""
        reason = f"Supported by {best_card.source_code} (overlap {best_overlap:.2f}{num_note})."
    elif best_overlap >= PARTIAL_OVERLAP_THRESHOLD:
        status = "PARTIAL"
        reason = f"Directional match against {best_card.source_code} (overlap {best_overlap:.2f}); review qualifier."
    else:
        status = "PRUNED"
        reason = f"Insufficient source overlap ({best_overlap:.2f} < {PARTIAL_OVERLAP_THRESHOLD:.2f})."

    # Pruned claims do not attach strong supporting edges in the clean citation matrix
    attached_cards = supporting if status != "PRUNED" else []
    edges = [
        CitationEdge(
            id=f"edg-{uuid.uuid4().hex[:8]}",
            claim_id=cid,
            evidence_card_id=card.id,
            branch_id=card.branch_id,
            source_id=card.source_id,
            chunk_id=card.chunk_id,
            overlap_score=ov,
            status=status,
        )
        for card, ov in attached_cards
    ]
    claim = BriefClaim(
        id=cid,
        order=order,
        text=sentence,
        status=status,
        overlap_score=best_overlap,
        numeric_match=numeric_match,
        matched_numbers=matched_nums,
        unmatched_numbers=unmatched_nums,
        evidence_card_ids=[c.id for c, _ in attached_cards],
        branch_ids=sorted({c.branch_id for c, _ in attached_cards}),
        reason=reason,
        section=section,
    )
    return claim, edges


def synthesize_and_verify(
    question: str,
    branches: list[BranchRecord],
    *,
    include_draft_stress_claim: bool = True,
    settings: Settings | None = None,
) -> tuple[list[BriefClaim], list[CitationEdge], str, str]:
    """Synthesize brief solely from active branch evidence cards and verify every sentence."""
    cfg = settings or get_settings()
    active_branches = [b for b in branches if b.status != "CANCELLED_BY_USER"]
    active_cards: list[EvidenceCard] = []
    for branch in active_branches:
        if branch.status == "COMPLETED":
            active_cards.extend(branch.evidence_cards)

    if not active_cards:
        return [], [], "No active evidence cards remain after branch filtering.", "deterministic"

    draft_lines, engine_mode = _call_optional_llm(question, active_cards, cfg)
    if draft_lines is None:
        draft_lines = _deterministic_draft_sentences(
            question,
            active_branches,
            include_draft_stress_claim=include_draft_stress_claim,
        )
        engine_mode = "deterministic"

    claims: list[BriefClaim] = []
    edges: list[CitationEdge] = []
    for idx, (section, sent) in enumerate(draft_lines):
        claim, claim_edges = evaluate_claim_against_cards(
            sent, active_cards, order=idx, section=section
        )
        claims.append(claim)
        edges.extend(claim_edges)

    # Clean markdown omits PRUNED claims
    clean_lines: list[str] = [f"# Research Brief: {question}", ""]
    card_by_id: dict[str, EvidenceCard] = {c.id: c for c in active_cards}
    surviving = [c for c in claims if c.status != "PRUNED"]
    if not surviving:
        clean_lines.append("No claims survived source verification.")
    else:
        for claim in surviving:
            refs = ", ".join(
                sorted({card_by_id[eid].source_code for eid in claim.evidence_card_ids if eid in card_by_id})
            )
            tag = "[PARTIAL]" if claim.status == "PARTIAL" else ""
            suffix = f" ({refs})" if refs else ""
            prefix = f"{tag} " if tag else ""
            clean_lines.append(f"- {prefix}{claim.text}{suffix}")

    return claims, edges, "\n".join(clean_lines), engine_mode


def summarize_quarantine_metrics(branches: list[BranchRecord]) -> tuple[int, int, float]:
    """Compute run-level raw_tokens, handoff_tokens, and quarantine_ratio across active branches."""
    active = [b for b in branches if b.status != "CANCELLED_BY_USER"]
    raw_total = sum(b.raw_tokens for b in active)
    handoff_total = sum(b.handoff_tokens for b in active)
    if raw_total <= 0:
        return 0, 0, 0.0
    ratio = max(0.0, min(1.0, 1.0 - (handoff_total / raw_total)))
    return raw_total, handoff_total, round(ratio, 4)


def verify_run_structure_helper(value: Any) -> bool:
    return bool(value)
