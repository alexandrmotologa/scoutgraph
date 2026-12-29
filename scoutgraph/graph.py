"""LangGraph Send() parallel fan-out/fan-in deep-research harness with live steering."""

from __future__ import annotations

import operator
import threading
import time
import uuid
from collections.abc import Callable
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from scoutgraph.config import MAX_SUBTASKS, log_event
from scoutgraph.models import ArtifactRecord, BranchRecord, BriefClaim, CitationEdge, RunRecord, SubTask
from scoutgraph.planner import plan_research_subtasks
from scoutgraph.storage import StorageBackend, utc_now_iso
from scoutgraph.verifier import summarize_quarantine_metrics, synthesize_and_verify
from scoutgraph.workers import execute_branch_worker


class _CancelRegistry:
    """Thread-safe registry for mid-flight branch cancellations during active runs."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cancelled: dict[str, set[str]] = {}

    def cancel(self, run_id: str, branch_id: str) -> None:
        with self._lock:
            self._cancelled.setdefault(run_id, set()).add(branch_id)

    def is_cancelled(self, run_id: str, branch_id: str) -> bool:
        with self._lock:
            return branch_id in self._cancelled.get(run_id, set())

    def clear(self, run_id: str) -> None:
        with self._lock:
            self._cancelled.pop(run_id, None)


CANCEL_REGISTRY = _CancelRegistry()


class ResearchGraphState(TypedDict):
    workspace_id: str
    run_id: str
    question: str
    preset_key: str | None
    include_draft_stress_claim: bool
    subtasks: list[SubTask]
    branch_results: Annotated[list[BranchRecord], operator.add]
    artifacts: Annotated[list[ArtifactRecord], operator.add]
    brief_claims: list[BriefClaim]
    citation_edges: list[CitationEdge]
    summary_markdown: str
    engine_mode: str
    raw_tokens: int
    handoff_tokens: int
    quarantine_ratio: float


class WorkerDispatchState(TypedDict):
    workspace_id: str
    run_id: str
    subtask: SubTask


EventCallback = Callable[[str, dict[str, Any]], None]


def build_research_graph(
    storage: StorageBackend,
    on_event: EventCallback | None = None,
):
    """Compile the LangGraph StateGraph using Send() fan-out and reducer fan-in."""

    def emit(event: str, payload: dict[str, Any]) -> None:
        if on_event is not None:
            on_event(event, payload)

    def planner_node(state: ResearchGraphState) -> dict[str, Any]:
        subtasks = plan_research_subtasks(state["question"], preset_key=state.get("preset_key"))
        subtasks = subtasks[:MAX_SUBTASKS]
        now = utc_now_iso()
        for task in subtasks:
            queued = BranchRecord(
                id=task.id,
                run_id=state["run_id"],
                branch_order=task.branch_order,
                angle=task.angle,
                query=task.search_query,
                status="QUEUED",
                is_injected=False,
                created_at=now,
                updated_at=now,
            )
            storage.save_branch(state["workspace_id"], queued)
        emit(
            "planner",
            {
                "run_id": state["run_id"],
                "branches": [
                    {
                        "id": t.id,
                        "angle": t.angle,
                        "query": t.search_query,
                        "branch_order": t.branch_order,
                        "status": "QUEUED",
                    }
                    for t in subtasks
                ],
            },
        )
        return {"subtasks": subtasks}

    def fan_out_branches(state: ResearchGraphState) -> list[Send]:
        return [
            Send(
                "research_worker",
                {
                    "workspace_id": state["workspace_id"],
                    "run_id": state["run_id"],
                    "subtask": task,
                },
            )
            for task in state["subtasks"]
        ]

    def research_worker_node(state: WorkerDispatchState) -> dict[str, Any]:
        task = state["subtask"]
        run_id = state["run_id"]
        workspace_id = state["workspace_id"]
        emit(
            "branch_started",
            {"run_id": run_id, "branch_id": task.id, "angle": task.angle, "status": "RUNNING"},
        )
        cancelled = CANCEL_REGISTRY.is_cancelled(run_id, task.id)
        if not cancelled:
            try:
                cancelled = storage.get_branch_status(workspace_id, run_id, task.id) == "CANCELLED_BY_USER"
            except Exception:
                cancelled = False
        branch, artifacts = execute_branch_worker(
            storage=storage,
            workspace_id=workspace_id,
            run_id=run_id,
            subtask=task,
            is_cancelled=cancelled,
        )
        storage.save_branch(workspace_id, branch)
        if artifacts:
            storage.save_artifacts(workspace_id, artifacts)

        event_name = "branch_cancelled" if branch.status == "CANCELLED_BY_USER" else "branch_completed"
        emit(event_name, {"run_id": run_id, "branch": branch.model_dump()})
        return {"branch_results": [branch], "artifacts": artifacts}

    def synthesizer_and_verifier_node(state: ResearchGraphState) -> dict[str, Any]:
        ordered = sorted(state["branch_results"], key=lambda b: b.branch_order)
        # Re-read any cancellation applied in-memory or by another worker via storage
        persisted_run = storage.get_run(state["workspace_id"], state["run_id"])
        cancelled_ids = {
            b.id for b in (persisted_run.branches if persisted_run else []) if b.status == "CANCELLED_BY_USER"
        }
        for br in ordered:
            if (
                CANCEL_REGISTRY.is_cancelled(state["run_id"], br.id) or br.id in cancelled_ids
            ) and br.status != "CANCELLED_BY_USER":
                br.status = "CANCELLED_BY_USER"
                storage.save_branch(state["workspace_id"], br)

        emit("synthesizer", {"run_id": state["run_id"], "active_branches": len([b for b in ordered if b.status != "CANCELLED_BY_USER"])})
        claims, edges, summary_md, engine_mode = synthesize_and_verify(
            question=state["question"],
            branches=ordered,
            include_draft_stress_claim=state["include_draft_stress_claim"],
        )
        raw_t, handoff_t, q_ratio = summarize_quarantine_metrics(ordered)
        emit(
            "verifier",
            {
                "run_id": state["run_id"],
                "verified_count": sum(1 for c in claims if c.status == "VERIFIED"),
                "partial_count": sum(1 for c in claims if c.status == "PARTIAL"),
                "pruned_count": sum(1 for c in claims if c.status == "PRUNED"),
                "quarantine_ratio": q_ratio,
            },
        )
        return {
            "brief_claims": claims,
            "citation_edges": edges,
            "summary_markdown": summary_md,
            "engine_mode": engine_mode,
            "raw_tokens": raw_t,
            "handoff_tokens": handoff_t,
            "quarantine_ratio": q_ratio,
        }

    builder = StateGraph(ResearchGraphState)
    builder.add_node("planner", planner_node)
    builder.add_node("research_worker", research_worker_node)
    builder.add_node("synthesizer_and_verifier", synthesizer_and_verifier_node)
    builder.add_edge(START, "planner")
    builder.add_conditional_edges("planner", fan_out_branches, ["research_worker"])
    builder.add_edge("research_worker", "synthesizer_and_verifier")
    builder.add_edge("synthesizer_and_verifier", END)
    return builder.compile()


def execute_research_run(
    storage: StorageBackend,
    workspace_id: str,
    question: str,
    *,
    preset_key: str | None = None,
    include_draft_stress_claim: bool = True,
    on_event: EventCallback | None = None,
) -> RunRecord:
    """Create a run, execute LangGraph Send() parallel branches, verify claims, and persist."""
    started = time.perf_counter()
    run_id = f"run-{uuid.uuid4().hex[:10]}"
    now = utc_now_iso()

    initial_run = RunRecord(
        run_id=run_id,
        workspace_id=workspace_id,
        question=question,
        preset_key=preset_key,
        status="RUNNING",
        engine_mode="deterministic",
        created_at=now,
        updated_at=now,
    )
    storage.save_run(initial_run)
    if on_event is not None:
        on_event("run_created", {"run_id": run_id, "question": question})

    try:
        graph = build_research_graph(storage=storage, on_event=on_event)
        final_state = graph.invoke(
            {
                "workspace_id": workspace_id,
                "run_id": run_id,
                "question": question,
                "preset_key": preset_key,
                "include_draft_stress_claim": include_draft_stress_claim,
                "subtasks": [],
                "branch_results": [],
                "artifacts": [],
                "brief_claims": [],
                "citation_edges": [],
                "summary_markdown": "",
                "engine_mode": "deterministic",
                "raw_tokens": 0,
                "handoff_tokens": 0,
                "quarantine_ratio": 0.0,
            }
        )
        ordered_branches = sorted(final_state["branch_results"], key=lambda b: b.branch_order)
        elapsed_ms = max(1, int((time.perf_counter() - started) * 1000))
        completed_run = RunRecord(
            run_id=run_id,
            workspace_id=workspace_id,
            question=question,
            preset_key=preset_key,
            status="COMPLETED",
            engine_mode=final_state["engine_mode"],
            raw_tokens=final_state["raw_tokens"],
            handoff_tokens=final_state["handoff_tokens"],
            quarantine_ratio=final_state["quarantine_ratio"],
            brief_claims=final_state["brief_claims"],
            citation_edges=final_state["citation_edges"],
            summary_markdown=final_state["summary_markdown"],
            branches=ordered_branches,
            latency_ms=elapsed_ms,
            created_at=now,
            updated_at=utc_now_iso(),
        )
        storage.save_run(completed_run)
        log_event(
            "run_completed",
            run_id=run_id,
            branches=len(ordered_branches),
            raw_tokens=completed_run.raw_tokens,
            handoff_tokens=completed_run.handoff_tokens,
            quarantine_ratio=completed_run.quarantine_ratio,
            latency_ms=elapsed_ms,
        )
        if on_event is not None:
            on_event("complete", {"run": completed_run.model_dump()})
        return completed_run
    except Exception as exc:
        elapsed_ms = max(1, int((time.perf_counter() - started) * 1000))
        failed_run = initial_run.model_copy(
            update={"status": "FAILED", "latency_ms": elapsed_ms, "updated_at": utc_now_iso()}
        )
        storage.save_run(failed_run)
        log_event("run_failed", run_id=run_id, error=str(exc))
        raise
    finally:
        CANCEL_REGISTRY.clear(run_id)


def cancel_branch_and_resynthesize(
    storage: StorageBackend,
    workspace_id: str,
    run_id: str,
    branch_id: str,
) -> RunRecord | None:
    """Cancel a branch (cooperatively if running, or mutate + re-synthesize if finished)."""
    CANCEL_REGISTRY.cancel(run_id, branch_id)
    run = storage.get_run(workspace_id, run_id)
    if run is None:
        return None

    target = next((b for b in run.branches if b.id == branch_id), None)
    if target is None:
        return None

    target.status = "CANCELLED_BY_USER"
    target.updated_at = utc_now_iso()
    storage.save_branch(workspace_id, target)

    # While a LangGraph stream is still RUNNING, persist cancellation and let synthesizer re-read it
    if run.status == "RUNNING":
        log_event("branch_cancelled_mid_flight", run_id=run_id, branch_id=branch_id)
        return run

    include_stress = any(c.section == "Draft Risk Check" for c in run.brief_claims)
    claims, edges, summary_md, engine_mode = synthesize_and_verify(
        question=run.question,
        branches=run.branches,
        include_draft_stress_claim=include_stress,
    )
    raw_t, handoff_t, q_ratio = summarize_quarantine_metrics(run.branches)
    updated = run.model_copy(
        update={
            "raw_tokens": raw_t,
            "handoff_tokens": handoff_t,
            "quarantine_ratio": q_ratio,
            "brief_claims": claims,
            "citation_edges": edges,
            "summary_markdown": summary_md,
            "engine_mode": engine_mode,
            "updated_at": utc_now_iso(),
        }
    )
    storage.save_run(updated)
    log_event("branch_cancelled_resynthesized", run_id=run_id, branch_id=branch_id, quarantine_ratio=q_ratio)
    return updated


def inject_branch_and_resynthesize(
    storage: StorageBackend,
    workspace_id: str,
    run_id: str,
    angle: str,
    query: str | None = None,
) -> tuple[RunRecord | None, str | None]:
    """Execute one new isolated branch and incrementally re-synthesize without re-running siblings."""
    run = storage.get_run(workspace_id, run_id)
    if run is None:
        return None, "not_found"
    if len(run.branches) >= MAX_SUBTASKS:
        return run, "branch_limit"
    normalized_angle = " ".join(angle.strip().lower().split())
    if any(" ".join(b.angle.strip().lower().split()) == normalized_angle for b in run.branches):
        return run, "duplicate_angle"

    effective_query = (query or f"{angle} {run.question}").strip()
    subtask = SubTask(
        id=f"br-{uuid.uuid4().hex[:8]}",
        angle=angle,
        search_query=effective_query,
        branch_order=len(run.branches),
        is_injected=True,
    )
    branch, artifacts = execute_branch_worker(
        storage=storage,
        workspace_id=workspace_id,
        run_id=run_id,
        subtask=subtask,
        is_cancelled=False,
    )
    storage.save_branch(workspace_id, branch)
    if artifacts:
        storage.save_artifacts(workspace_id, artifacts)

    all_branches = [*run.branches, branch]
    include_stress = any(c.section == "Draft Risk Check" for c in run.brief_claims)
    claims, edges, summary_md, engine_mode = synthesize_and_verify(
        question=run.question,
        branches=all_branches,
        include_draft_stress_claim=include_stress,
    )
    raw_t, handoff_t, q_ratio = summarize_quarantine_metrics(all_branches)
    updated = run.model_copy(
        update={
            "branches": all_branches,
            "raw_tokens": raw_t,
            "handoff_tokens": handoff_t,
            "quarantine_ratio": q_ratio,
            "brief_claims": claims,
            "citation_edges": edges,
            "summary_markdown": summary_md,
            "engine_mode": engine_mode,
            "updated_at": utc_now_iso(),
        }
    )
    storage.save_run(updated)
    log_event("branch_injected_resynthesized", run_id=run_id, branch_id=branch.id, status=branch.status)
    return updated, None
