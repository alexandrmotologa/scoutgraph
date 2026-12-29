"""Deterministic research planner decomposing questions into 3..5 parallel angles."""

from __future__ import annotations

import uuid

from scoutgraph.config import MAX_INITIAL_SUBTASKS, MIN_INITIAL_SUBTASKS
from scoutgraph.models import SubTask
from scoutgraph.seed import PRESET_QUERIES

_FACET_RULES: list[tuple[tuple[str, ...], str, str]] = [
    (
        ("cost", "price", "pricing", "tco", "spend", "budget", "billing", "savings", "pinecone"),
        "Cost and pricing",
        "cost pricing monthly spend TCO savings break-even",
    ),
    (
        ("gdpr", "privacy", "residency", "eu", "subprocessor", "dsar", "erasure", "scc"),
        "GDPR and EU residency",
        "GDPR EU data residency subprocessor Article 17 erasure DSAR SCC",
    ),
    (
        ("latency", "perf", "performance", "throughput", "qps", "recall", "hnsw", "speed"),
        "Latency and recall",
        "latency p95 throughput QPS recall HNSW benchmark",
    ),
    (
        ("ops", "risk", "migration", "cutover", "rollback", "vacuum", "incident", "maintenance"),
        "Operations and risk",
        "operations migration risk cutover rollback maintenance vacuum",
    ),
    (
        ("accuracy", "hallucination", "quality", "eval", "deflection", "citation"),
        "Accuracy and quality",
        "accuracy hallucination citation deflection evaluation error rate",
    ),
    (
        ("integration", "effort", "engineering", "build", "timeline", "weeks"),
        "Integration effort",
        "integration engineering effort weeks rollout middleware maintenance",
    ),
    (
        ("lock-in", "lockin", "vendor", "exit", "portability", "switching"),
        "Vendor lock-in",
        "vendor lock-in portability switching cost exit export SLA",
    ),
    (
        ("encrypt", "encryption", "kms", "tls", "key", "soc2", "soc 2", "cc6"),
        "Encryption and controls",
        "SOC 2 encryption TLS AES-256 KMS key rotation prompt injection",
    ),
    (
        ("tenant", "isolation", "rls", "multi-tenant", "cross-tenant", "leak"),
        "Tenant isolation and RLS",
        "tenant isolation RLS PostgreSQL row-level security SECURITY INVOKER",
    ),
    (
        ("audit", "log", "logging", "retention", "evidence", "rate limit"),
        "Audit logs and retention",
        "audit logging retention policy SOC 2 evidence rate limiting",
    ),
]


def _make_subtask(order: int, angle: str, query: str, is_injected: bool = False) -> SubTask:
    return SubTask(
        id=f"br-{uuid.uuid4().hex[:8]}",
        angle=angle,
        search_query=query,
        branch_order=order,
        is_injected=is_injected,
    )


def plan_research_subtasks(question: str, preset_key: str | None = None) -> list[SubTask]:
    """Emit 3 to 5 typed, non-overlapping SubTask branches for parallel Send() execution."""
    q_clean = " ".join(question.strip().split())
    q_lower = q_clean.lower()

    if preset_key:
        for preset in PRESET_QUERIES:
            if preset.key == preset_key:
                tasks: list[SubTask] = []
                for idx, angle in enumerate(preset.suggested_angles[:MAX_INITIAL_SUBTASKS]):
                    tasks.append(_make_subtask(idx, angle, f"{angle} {preset.question}"))
                return tasks

    matched: list[tuple[str, str]] = []
    seen_angles: set[str] = set()
    for triggers, angle, terms in _FACET_RULES:
        if any(t in q_lower for t in triggers) and angle not in seen_angles:
            seen_angles.add(angle)
            matched.append((angle, f"{terms} {q_clean}"))

    # Fill up to minimum 3 distinct analytical dimensions if prompt is broad
    default_fallbacks = [
        ("Technical evidence", f"benchmark architecture metrics {q_clean}"),
        ("Compliance and security", f"GDPR SOC 2 security isolation encryption {q_clean}"),
        ("Cost and operational risk", f"cost savings operational risk migration maintenance {q_clean}"),
        ("Portability and trade-offs", f"vendor lock-in portability exit evaluation {q_clean}"),
    ]
    for angle, query in default_fallbacks:
        if len(matched) >= MIN_INITIAL_SUBTASKS:
            break
        if angle not in seen_angles:
            seen_angles.add(angle)
            matched.append((angle, query))

    selected = matched[:MAX_INITIAL_SUBTASKS]
    return [_make_subtask(idx, angle, query) for idx, (angle, query) in enumerate(selected)]
