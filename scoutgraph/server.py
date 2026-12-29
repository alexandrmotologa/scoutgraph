"""FastAPI REST and Server-Sent Events API for scoutgraph."""

from __future__ import annotations

import asyncio
import json
import queue
import threading
import time
from importlib.metadata import version as pkg_version
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse

from scoutgraph import __version__
from scoutgraph.config import MAX_SUBTASKS, get_settings, log_event, validate_workspace_id
from scoutgraph.graph import (
    cancel_branch_and_resynthesize,
    execute_research_run,
    inject_branch_and_resynthesize,
)
from scoutgraph.models import (
    CreateRunRequest,
    CreateSourceRequest,
    ImportUrlRequest,
    InjectBranchRequest,
    VerifyClaimRequest,
)
from scoutgraph.seed import PRESET_QUERIES
from scoutgraph.ssrf import fetch_safe_url_text
from scoutgraph.storage import StorageBackend, get_storage, utc_now_iso
from scoutgraph.verifier import evaluate_claim_against_cards


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="scoutgraph API",
        version=__version__,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-Scoutgraph-Workspace-Id"],
    )

    @app.middleware("http")
    async def security_headers_middleware(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        return response

    @app.exception_handler(Exception)
    async def global_exception_handler(request: Request, exc: Exception):
        log_event("unhandled_error", path=request.url.path, error=type(exc).__name__)
        return JSONResponse(
            status_code=500,
            content={"detail": "An internal server error occurred. Please retry."},
        )

    def resolve_workspace(
        x_scoutgraph_workspace_id: str | None = Header(default=None),
    ) -> str:
        try:
            return validate_workspace_id(x_scoutgraph_workspace_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    _fallback_rl_lock = threading.Lock()
    _fallback_rl_buckets: dict[str, tuple[float, int]] = {}

    def _resolve_client_ip(request: Request) -> str:
        forwarded = request.headers.get("x-forwarded-for") or ""
        if forwarded:
            first_hop = forwarded.split(",")[0].strip()
            if first_hop:
                return first_hop
        return request.client.host if request.client else "unknown"

    def _consume_fallback_rate_limit(bucket_key: str, limit: int, window_seconds: int) -> tuple[bool, int, int]:
        now = time.time()
        with _fallback_rl_lock:
            # Prune expired buckets when map grows
            if len(_fallback_rl_buckets) > 512:
                expired = [k for k, (ws, _) in _fallback_rl_buckets.items() if now - ws >= window_seconds]
                for key in expired:
                    _fallback_rl_buckets.pop(key, None)
            entry = _fallback_rl_buckets.get(bucket_key)
            if not entry or (now - entry[0]) >= window_seconds:
                _fallback_rl_buckets[bucket_key] = (now, 1)
                return True, max(0, limit - 1), 0
            new_count = entry[1] + 1
            _fallback_rl_buckets[bucket_key] = (entry[0], new_count)
            if new_count > limit:
                return False, 0, max(1, int(window_seconds - (now - entry[0])))
            return True, max(0, limit - new_count), 0

    def enforce_rate_limit(
        request: Request,
        workspace_id: str,
        storage: StorageBackend,
        scope: str = "api",
    ) -> None:
        cfg = get_settings()
        client_ip = _resolve_client_ip(request)
        # Scope bucket by IP (not client-chosen workspace_id) so rotating headers cannot bypass limits
        bucket = f"sg:{scope}:ip:{client_ip}".lower()
        safe_bucket = "".join(ch if (ch.isalnum() or ch in ":_-") else "_" for ch in bucket)[:120]
        try:
            allowed, remaining, retry_after = storage.consume_rate_limit(
                bucket_key=safe_bucket,
                limit=cfg.rate_limit_requests,
                window_seconds=cfg.rate_limit_window_seconds,
            )
        except Exception as exc:
            log_event("rate_limit_fallback_memory", error=type(exc).__name__, workspace_id=workspace_id)
            allowed, remaining, retry_after = _consume_fallback_rate_limit(
                safe_bucket, cfg.rate_limit_requests, cfg.rate_limit_window_seconds
            )
        if not allowed:
            raise HTTPException(
                status_code=429,
                detail="Rate limit exceeded. Please wait before submitting more requests.",
                headers={"Retry-After": str(retry_after), "X-RateLimit-Remaining": str(remaining)},
            )

    @app.get("/api/health")
    @app.get("/health")
    def health() -> dict[str, Any]:
        cfg = get_settings()
        storage = get_storage()
        try:
            lg_version = pkg_version("langgraph")
        except Exception:
            lg_version = "unknown"
        return {
            "status": "ok",
            "version": __version__,
            "storage_backend": storage.backend_name,
            "langgraph_version": lg_version,
            "llm_provider": cfg.active_llm_provider,
            "max_branches": MAX_SUBTASKS,
            "url_ingest_enabled": cfg.enable_url_ingest,
        }

    @app.get("/api/presets")
    def list_presets() -> dict[str, Any]:
        return {"presets": [p.model_dump() for p in PRESET_QUERIES]}

    @app.get("/api/sources")
    def list_sources(
        limit: int = Query(default=50, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
        workspace_id: str = Depends(resolve_workspace),
    ) -> dict[str, Any]:
        storage = get_storage()
        storage.ensure_workspace_seeded(workspace_id)
        items = storage.list_sources(workspace_id, limit=limit, offset=offset)
        return {"sources": [s.model_dump() for s in items], "count": len(items)}

    @app.post("/api/sources", status_code=201)
    def create_source(
        payload: CreateSourceRequest,
        request: Request,
        workspace_id: str = Depends(resolve_workspace),
    ) -> dict[str, Any]:
        storage = get_storage()
        storage.ensure_workspace_seeded(workspace_id)
        enforce_rate_limit(request, workspace_id, storage, scope="sources")
        source = storage.create_source(
            workspace_id=workspace_id,
            title=payload.title,
            domain_tag=payload.domain_tag,
            published_date=payload.published_date,
            content=payload.content,
        )
        log_event("source_created", workspace_id=workspace_id, source_code=source.source_code, chunks=source.chunk_count)
        return {"source": source.model_dump()}

    @app.post("/api/sources/import-url", status_code=201)
    def import_source_url(
        payload: ImportUrlRequest,
        request: Request,
        workspace_id: str = Depends(resolve_workspace),
    ) -> dict[str, Any]:
        cfg = get_settings()
        if not cfg.enable_url_ingest:
            raise HTTPException(
                status_code=403,
                detail="URL import is disabled in this environment. Upload Markdown or TXT content instead.",
            )
        storage = get_storage()
        storage.ensure_workspace_seeded(workspace_id)
        enforce_rate_limit(request, workspace_id, storage, scope="import")
        try:
            fetched_title, fetched_body = fetch_safe_url_text(payload.url)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=502, detail="Could not fetch remote HTTPS document.") from exc

        source = storage.create_source(
            workspace_id=workspace_id,
            title=(payload.title or fetched_title).strip(),
            domain_tag=payload.domain_tag,
            published_date=utc_now_iso()[:10],
            content=fetched_body,
            source_url=payload.url.strip(),
        )
        return {"source": source.model_dump()}

    @app.delete("/api/sources/{source_id}")
    def delete_source(
        source_id: str,
        workspace_id: str = Depends(resolve_workspace),
    ) -> dict[str, Any]:
        storage = get_storage()
        deleted = storage.delete_source(workspace_id, source_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Custom source not found.")
        return {"deleted": True, "source_id": source_id}

    @app.get("/api/runs")
    def list_runs(
        limit: int = Query(default=20, ge=1, le=50),
        offset: int = Query(default=0, ge=0),
        workspace_id: str = Depends(resolve_workspace),
    ) -> dict[str, Any]:
        storage = get_storage()
        storage.ensure_workspace_seeded(workspace_id)
        runs = storage.list_runs(workspace_id, limit=limit, offset=offset)
        return {"runs": [r.model_dump() for r in runs], "count": len(runs)}

    @app.post("/api/runs", status_code=201)
    def create_run(
        payload: CreateRunRequest,
        request: Request,
        workspace_id: str = Depends(resolve_workspace),
    ) -> dict[str, Any]:
        storage = get_storage()
        storage.ensure_workspace_seeded(workspace_id)
        enforce_rate_limit(request, workspace_id, storage, scope="runs")
        run = execute_research_run(
            storage=storage,
            workspace_id=workspace_id,
            question=payload.question,
            preset_key=payload.preset_key,
            include_draft_stress_claim=payload.include_draft_stress_claim,
        )
        return {"run": run.model_dump()}

    @app.post("/api/runs/stream")
    async def stream_run(
        payload: CreateRunRequest,
        request: Request,
        workspace_id: str = Depends(resolve_workspace),
    ):
        storage = get_storage()
        storage.ensure_workspace_seeded(workspace_id)
        enforce_rate_limit(request, workspace_id, storage, scope="runs")

        event_queue: queue.Queue[tuple[str, dict[str, Any]] | None] = queue.Queue()

        def on_event(event: str, data: dict[str, Any]) -> None:
            event_queue.put((event, data))

        def worker() -> None:
            try:
                execute_research_run(
                    storage=storage,
                    workspace_id=workspace_id,
                    question=payload.question,
                    preset_key=payload.preset_key,
                    include_draft_stress_claim=payload.include_draft_stress_claim,
                    on_event=on_event,
                )
            except Exception as exc:
                log_event("stream_run_error", error=type(exc).__name__)
                event_queue.put(("error", {"detail": "Research execution failed."}))
            finally:
                event_queue.put(None)

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()

        async def event_generator():
            while True:
                if await request.is_disconnected():
                    break
                try:
                    item = await asyncio.to_thread(event_queue.get, True, 0.25)
                except queue.Empty:
                    yield ": keep-alive\n\n"
                    continue
                if item is None:
                    break
                event_name, data = item
                yield f"event: {event_name}\ndata: {json.dumps(data, default=str)}\n\n"

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache, no-transform",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    @app.get("/api/runs/{run_id}")
    def get_run(
        run_id: str,
        workspace_id: str = Depends(resolve_workspace),
    ) -> dict[str, Any]:
        storage = get_storage()
        run = storage.get_run(workspace_id, run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="Research run not found.")
        return {"run": run.model_dump()}

    @app.get("/api/runs/{run_id}/artifacts")
    def get_run_artifacts(
        run_id: str,
        limit: int = Query(default=60, ge=1, le=200),
        workspace_id: str = Depends(resolve_workspace),
    ) -> dict[str, Any]:
        storage = get_storage()
        run = storage.get_run(workspace_id, run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="Research run not found.")
        artifacts = storage.list_artifacts(workspace_id, run_id, limit=limit)
        return {"artifacts": [a.model_dump() for a in artifacts], "count": len(artifacts)}

    @app.post("/api/runs/{run_id}/branches/{branch_id}/cancel")
    def cancel_branch(
        run_id: str,
        branch_id: str,
        request: Request,
        workspace_id: str = Depends(resolve_workspace),
    ) -> dict[str, Any]:
        storage = get_storage()
        enforce_rate_limit(request, workspace_id, storage, scope="steer")
        updated = cancel_branch_and_resynthesize(storage, workspace_id, run_id, branch_id)
        if updated is None:
            raise HTTPException(status_code=404, detail="Run or branch not found.")
        return {"run": updated.model_dump()}

    @app.post("/api/runs/{run_id}/branches/inject")
    def inject_branch(
        run_id: str,
        payload: InjectBranchRequest,
        request: Request,
        workspace_id: str = Depends(resolve_workspace),
    ) -> dict[str, Any]:
        storage = get_storage()
        enforce_rate_limit(request, workspace_id, storage, scope="steer")
        updated, err = inject_branch_and_resynthesize(
            storage,
            workspace_id,
            run_id,
            angle=payload.angle,
            query=payload.query,
        )
        if err == "not_found" or updated is None:
            raise HTTPException(status_code=404, detail="Research run not found.")
        if err == "branch_limit":
            raise HTTPException(
                status_code=409,
                detail=f"Maximum parallel branch limit ({MAX_SUBTASKS}) reached for this run.",
            )
        if err == "duplicate_angle":
            raise HTTPException(
                status_code=409,
                detail="A branch with this research angle already exists in this run.",
            )
        return {"run": updated.model_dump()}

    @app.post("/api/runs/{run_id}/verify-claim")
    def verify_custom_claim(
        run_id: str,
        payload: VerifyClaimRequest,
        request: Request,
        workspace_id: str = Depends(resolve_workspace),
    ) -> dict[str, Any]:
        storage = get_storage()
        enforce_rate_limit(request, workspace_id, storage, scope="verify")
        run = storage.get_run(workspace_id, run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="Research run not found.")
        active_cards = [
            card
            for br in run.branches
            if br.status == "COMPLETED"
            for card in br.evidence_cards
        ]
        claim, edges = evaluate_claim_against_cards(
            payload.claim,
            active_cards,
            order=len(run.brief_claims),
            section="User Check",
        )
        return {"claim": claim.model_dump(), "edges": [e.model_dump() for e in edges]}

    @app.delete("/api/runs/{run_id}")
    def delete_run(
        run_id: str,
        workspace_id: str = Depends(resolve_workspace),
    ) -> dict[str, Any]:
        storage = get_storage()
        deleted = storage.delete_run(workspace_id, run_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Research run not found.")
        return {"deleted": True, "run_id": run_id}

    return app


app = create_app()
