"""Comprehensive pytest suite for scoutgraph deep-research harness."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from scoutgraph.config import MAX_SUBTASKS
from scoutgraph.embeddings import compute_quarantine_ratio, estimate_tokens
from scoutgraph.models import EvidenceCard
from scoutgraph.planner import plan_research_subtasks
from scoutgraph.server import create_app
from scoutgraph.ssrf import validate_safe_https_url
from scoutgraph.storage import SQLiteStorage, set_storage_for_tests
from scoutgraph.verifier import evaluate_claim_against_cards


@pytest.fixture()
def client(tmp_path):
    db_file = tmp_path / "test_scoutgraph.db"
    storage = SQLiteStorage(str(db_file))
    set_storage_for_tests(storage)
    app = create_app()
    with TestClient(app) as test_client:
        yield test_client
    set_storage_for_tests(None)


WS_HEADERS = {"X-Scoutgraph-Workspace-Id": "test-workspace-alpha"}
WS_OTHER = {"X-Scoutgraph-Workspace-Id": "test-workspace-beta"}


def test_planner_presets_and_custom_questions():
    preset_tasks = plan_research_subtasks(
        "Evaluate migrating our EU SaaS knowledge base from Pinecone to PostgreSQL pgvector across cost, GDPR, latency, and ops risk.",
        preset_key="pinecone-pgvector-eu",
    )
    assert len(preset_tasks) == 4
    assert len({t.angle for t in preset_tasks}) == 4

    custom_tasks = plan_research_subtasks("Compare security and latency costs for RAG systems.")
    assert 3 <= len(custom_tasks) <= 5
    assert all(t.id.startswith("br-") for t in custom_tasks)


def test_quarantine_ratio_math():
    assert compute_quarantine_ratio(0, 0) == 0.0
    assert compute_quarantine_ratio(1000, 200) == 0.8
    assert compute_quarantine_ratio(500, 600) == 0.0
    assert estimate_tokens("PostgreSQL pgvector costs $385/mo versus $1,420/mo.") > 5


def test_verifier_classifies_verified_partial_and_pruned():
    card = EvidenceCard(
        id="ev-1",
        branch_id="br-1",
        angle="Cost",
        source_id="ws:fin-pgv-01",
        source_code="FIN-PGV-01",
        doc_title="Vector Store TCO Benchmark",
        domain_tag="Cost & Pricing",
        published_date="2026-10-14",
        chunk_id="ws:fin-pgv-01:c0",
        chunk_index=0,
        claim="[Cost / FIN-PGV-01] PostgreSQL pgvector spend was $385/mo yielding 72.9% savings.",
        verbatim_quote=(
            "PostgreSQL 16 upgraded in Frankfurt increased database spend by $385/mo, "
            "yielding a 72.9% monthly infrastructure savings compared to $1,420/mo."
        ),
        confidence=0.91,
        token_count=24,
    )

    verified, v_edges = evaluate_claim_against_cards(
        "PostgreSQL 16 in Frankfurt increased spend by $385/mo yielding 72.9% savings compared to $1,420/mo.",
        [card],
    )
    assert verified.status == "VERIFIED"
    assert verified.numeric_match is True
    assert len(v_edges) == 1

    partial, _ = evaluate_claim_against_cards(
        "PostgreSQL infrastructure savings in Frankfurt require annual budget committee signoff.",
        [card],
    )
    assert partial.status == "PARTIAL"

    pruned, p_edges = evaluate_claim_against_cards(
        "Migration guarantees 100% zero-downtime cutover and sub-2ms global tail latency forever.",
        [card],
    )
    assert pruned.status == "PRUNED"
    assert pruned.numeric_match is False
    assert len(p_edges) == 0


def test_ssrf_blocks_non_https_and_private_targets():
    for bad_url in (
        "http://example.com/doc.txt",
        "https://localhost/internal",
        "https://127.0.0.1/secret",
        "https://169.254.169.254/latest/meta-data/",
        "https://10.0.0.5/private",
    ):
        with pytest.raises(ValueError):
            validate_safe_https_url(bad_url)


def test_health_and_presets(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["storage_backend"] == "sqlite"
    assert body["max_branches"] == MAX_SUBTASKS

    p = client.get("/api/presets")
    assert p.status_code == 200
    assert len(p.json()["presets"]) == 3


def test_full_run_quarantine_artifacts_cancel_inject_and_limit(client):
    resp = client.post(
        "/api/runs",
        headers=WS_HEADERS,
        json={
            "question": (
                "Evaluate migrating our EU SaaS knowledge base from Pinecone to PostgreSQL "
                "pgvector across cost, GDPR, latency, and ops risk."
            ),
            "preset_key": "pinecone-pgvector-eu",
            "include_draft_stress_claim": True,
        },
    )
    assert resp.status_code == 201
    run = resp.json()["run"]
    run_id = run["run_id"]
    assert run["status"] == "COMPLETED"
    assert len(run["branches"]) == 4
    assert run["raw_tokens"] > run["handoff_tokens"] > 0
    assert 0.30 <= run["quarantine_ratio"] <= 0.96

    statuses = {c["status"] for c in run["brief_claims"]}
    assert "VERIFIED" in statuses
    assert "PRUNED" in statuses
    assert len(run["citation_edges"]) > 0

    # Artifacts physically offloaded outside synthesizer context
    art_resp = client.get(f"/api/runs/{run_id}/artifacts", headers=WS_HEADERS)
    assert art_resp.status_code == 200
    assert art_resp.json()["count"] >= 4

    # Cancel one branch mid-flight/post-run and confirm totals & claims exclude it
    first_branch_id = run["branches"][0]["id"]
    original_raw = run["raw_tokens"]
    cancel_resp = client.post(
        f"/api/runs/{run_id}/branches/{first_branch_id}/cancel",
        headers=WS_HEADERS,
    )
    assert cancel_resp.status_code == 200
    updated_run = cancel_resp.json()["run"]
    cancelled = next(b for b in updated_run["branches"] if b["id"] == first_branch_id)
    assert cancelled["status"] == "CANCELLED_BY_USER"
    assert updated_run["raw_tokens"] < original_raw

    # Inject 5th branch (relevant) and 6th branch (off-topic -> NO_EVIDENCE or graceful)
    inj1 = client.post(
        f"/api/runs/{run_id}/branches/inject",
        headers=WS_HEADERS,
        json={"angle": "SOC 2 encryption controls"},
    )
    assert inj1.status_code == 200
    assert len(inj1.json()["run"]["branches"]) == 5

    inj2 = client.post(
        f"/api/runs/{run_id}/branches/inject",
        headers=WS_HEADERS,
        json={"angle": "DSAR retention policy"},
    )
    assert inj2.status_code == 200
    assert len(inj2.json()["run"]["branches"]) == 6

    # 7th branch must return 409 Conflict
    inj3 = client.post(
        f"/api/runs/{run_id}/branches/inject",
        headers=WS_HEADERS,
        json={"angle": "Extra angle past cap"},
    )
    assert inj3.status_code == 409

    # Custom claim verifier endpoint
    vc = client.post(
        f"/api/runs/{run_id}/verify-claim",
        headers=WS_HEADERS,
        json={"claim": "Guaranteed 100% zero incidents in 24 hours across 50 regions."},
    )
    assert vc.status_code == 200
    assert vc.json()["claim"]["status"] == "PRUNED"

    # Workspace isolation: other workspace cannot read or delete this run
    assert client.get(f"/api/runs/{run_id}", headers=WS_OTHER).status_code == 404
    assert client.delete(f"/api/runs/{run_id}", headers=WS_OTHER).status_code == 404

    # Cleanup via API
    del_resp = client.delete(f"/api/runs/{run_id}", headers=WS_HEADERS)
    assert del_resp.status_code == 200


def test_sse_stream_endpoint_emits_lifecycle_events(client):
    with client.stream(
        "POST",
        "/api/runs/stream",
        headers=WS_HEADERS,
        json={
            "question": "Assess SOC 2 Type II and GDPR readiness for a multi-tenant RAG SaaS.",
            "preset_key": "soc2-gdpr-rag",
        },
    ) as stream_resp:
        assert stream_resp.status_code == 200
        raw_text = "".join(stream_resp.iter_text())

    for expected in ("event: run_created", "event: planner", "event: branch_completed", "event: complete"):
        assert expected in raw_text


def test_source_upload_isolation_and_delete(client):
    create = client.post(
        "/api/sources",
        headers=WS_HEADERS,
        json={
            "title": "Internal EU Backup Memo",
            "domain_tag": "Operations & Risk",
            "published_date": "2026-12-01",
            "content": (
                "Our Frankfurt backup vault runs encrypted pg_dump snapshots every 6 hours with a verified "
                "restore time objective of 19 minutes across 3 availability zones."
            ),
        },
    )
    assert create.status_code == 201
    source_id = create.json()["source"]["id"]

    # Workspace B cannot see custom source uploaded by Workspace A
    list_b = client.get("/api/sources", headers=WS_OTHER).json()["sources"]
    assert all(s["id"] != source_id for s in list_b)

    # URL import disabled by default -> 403
    imp = client.post(
        "/api/sources/import-url",
        headers=WS_HEADERS,
        json={"url": "https://example.com/report.html"},
    )
    assert imp.status_code == 403

    # Delete custom source via API
    assert client.delete(f"/api/sources/{source_id}", headers=WS_HEADERS).status_code == 200


def test_off_topic_branch_reports_no_evidence_without_crashing(client):
    resp = client.post(
        "/api/runs",
        headers=WS_HEADERS,
        json={
            "question": "Evaluate migrating from Pinecone to pgvector across cost and GDPR.",
            "preset_key": "pinecone-pgvector-eu",
        },
    )
    run_id = resp.json()["run"]["run_id"]
    inj = client.post(
        f"/api/runs/{run_id}/branches/inject",
        headers=WS_HEADERS,
        json={
            "angle": "Martian botany irrigation",
            "query": "xylophone nebula permafrost chloroplast marsupial",
        },
    )
    assert inj.status_code == 200
    injected = inj.json()["run"]["branches"][-1]
    assert injected["status"] == "NO_EVIDENCE"
    assert injected["raw_tokens"] == 0
    assert client.delete(f"/api/runs/{run_id}", headers=WS_HEADERS).status_code == 200


def test_rate_limit_cannot_be_bypassed_by_rotating_workspace_header(tmp_path, monkeypatch):
    monkeypatch.setenv("SCOUTGRAPH_RATE_LIMIT_REQUESTS", "5")
    monkeypatch.setenv("SCOUTGRAPH_RATE_LIMIT_WINDOW_SECONDS", "60")
    storage = SQLiteStorage(str(tmp_path / "rl_test.db"))
    set_storage_for_tests(storage)
    app = create_app()
    try:
        with TestClient(app) as c:
            statuses = []
            for idx in range(7):
                resp = c.post(
                    "/api/runs",
                    headers={
                        "X-Scoutgraph-Workspace-Id": f"rotating-ws-{idx}",
                        "X-Forwarded-For": "203.0.113.42",
                    },
                    json={"question": "Evaluate migrating from Pinecone to pgvector across cost and GDPR."},
                )
                statuses.append(resp.status_code)
            assert statuses[:5] == [201, 201, 201, 201, 201]
            assert 429 in statuses[5:]
    finally:
        set_storage_for_tests(None)


def test_rate_limit_falls_back_to_memory_when_storage_fails(tmp_path, monkeypatch):
    monkeypatch.setenv("SCOUTGRAPH_RATE_LIMIT_REQUESTS", "5")
    monkeypatch.setenv("SCOUTGRAPH_RATE_LIMIT_WINDOW_SECONDS", "60")
    storage = SQLiteStorage(str(tmp_path / "rl_fail.db"))

    def boom(*args, **kwargs):
        raise RuntimeError("db unavailable")

    monkeypatch.setattr(storage, "consume_rate_limit", boom)
    set_storage_for_tests(storage)
    app = create_app()
    try:
        with TestClient(app) as c:
            statuses = []
            for _ in range(7):
                resp = c.post(
                    "/api/runs",
                    headers={
                        "X-Scoutgraph-Workspace-Id": "fallback-ws-1",
                        "X-Forwarded-For": "198.51.100.99",
                    },
                    json={"question": "Evaluate migrating from Pinecone to pgvector across cost and GDPR."},
                )
                statuses.append(resp.status_code)
            assert 429 in statuses[5:]
    finally:
        set_storage_for_tests(None)


def test_duplicate_injected_angle_returns_409_and_branch_status_persists(client):
    resp = client.post(
        "/api/runs",
        headers=WS_HEADERS,
        json={
            "question": "Evaluate migrating from Pinecone to pgvector across cost and GDPR.",
            "preset_key": "pinecone-pgvector-eu",
        },
    )
    run = resp.json()["run"]
    run_id = run["run_id"]
    existing_angle = run["branches"][0]["angle"].upper()

    dup = client.post(
        f"/api/runs/{run_id}/branches/inject",
        headers=WS_HEADERS,
        json={"angle": existing_angle},
    )
    assert dup.status_code == 409

    # Verify DB-backed mid-flight cancel leaves RUNNING run status intact
    from scoutgraph.graph import cancel_branch_and_resynthesize
    from scoutgraph.models import RunRecord
    from scoutgraph.storage import get_storage

    st = get_storage()
    first_br = run["branches"][0]["id"]
    running_copy = RunRecord(**{**run, "status": "RUNNING"})
    st.save_run(running_copy)
    updated = cancel_branch_and_resynthesize(st, "test-workspace-alpha", run_id, first_br)
    assert updated is not None
    assert updated.status == "RUNNING"
    assert st.get_branch_status("test-workspace-alpha", run_id, first_br) == "CANCELLED_BY_USER"

    assert client.delete(f"/api/runs/{run_id}", headers=WS_HEADERS).status_code == 200

