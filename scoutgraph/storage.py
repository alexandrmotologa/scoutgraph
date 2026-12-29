"""Dual persistence layer: Supabase PostgREST (pgvector + tsvector) and SQLite WAL fallback."""

from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from scoutgraph.config import (
    MAX_CHUNKS_PER_BRANCH,
    Settings,
    get_settings,
    log_event,
    validate_workspace_id,
)
from scoutgraph.embeddings import (
    chunk_text,
    cosine_similarity,
    embed_text,
    estimate_tokens,
    extract_keywords,
    vector_to_pg_literal,
)
from scoutgraph.models import (
    ArtifactRecord,
    ArtifactSummary,
    BranchRecord,
    ChunkRecord,
    RunRecord,
    SourceRecord,
)
from scoutgraph.seed import SEED_SOURCES

RUN_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{3,63}$")


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _build_source_chunks(
    workspace_id: str,
    source_id: str,
    source_code: str,
    title: str,
    domain_tag: str,
    published_date: str,
    content: str,
    is_seeded: bool,
) -> tuple[list[dict[str, Any]], list[float], int]:
    pieces = chunk_text(content)
    if not pieces:
        pieces = [content.strip()]
    chunk_rows: list[dict[str, Any]] = []
    total_tokens = 0
    for idx, piece in enumerate(pieces):
        tok_count = estimate_tokens(piece)
        total_tokens += tok_count
        chunk_id = f"{source_id}:c{idx}"
        emb = embed_text(f"{source_code} {title} {domain_tag}\n{piece}")
        chunk_rows.append(
            {
                "id": chunk_id,
                "workspace_id": workspace_id,
                "source_id": source_id,
                "source_code": source_code,
                "title": title,
                "domain_tag": domain_tag,
                "published_date": published_date,
                "chunk_index": idx,
                "content": piece,
                "token_count": tok_count,
                "embedding": emb,
                "is_seeded": is_seeded,
            }
        )
    doc_emb = embed_text(f"{source_code} {title} {domain_tag}\n{content[:1800]}")
    return chunk_rows, doc_emb, total_tokens


def _make_source_id(workspace_id: str, source_code: str) -> str:
    return f"{workspace_id}:{source_code.lower()}"


class SQLiteStorage:
    """Thread-safe local SQLite WAL persistence with full schema parity."""

    backend_name = "sqlite"

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._conn.execute("PRAGMA busy_timeout=5000")
            self._init_schema()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS scoutgraph_workspaces (
              id TEXT PRIMARY KEY,
              created_at TEXT NOT NULL,
              last_seen_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS scoutgraph_sources (
              id TEXT PRIMARY KEY,
              workspace_id TEXT NOT NULL,
              source_code TEXT NOT NULL,
              title TEXT NOT NULL,
              domain_tag TEXT NOT NULL,
              published_date TEXT NOT NULL,
              content TEXT NOT NULL,
              source_url TEXT,
              chunk_count INTEGER NOT NULL DEFAULT 0,
              token_count INTEGER NOT NULL DEFAULT 0,
              is_seeded INTEGER NOT NULL DEFAULT 0,
              is_custom INTEGER NOT NULL DEFAULT 0,
              embedding_json TEXT NOT NULL,
              created_at TEXT NOT NULL,
              UNIQUE(workspace_id, source_code)
            );
            CREATE INDEX IF NOT EXISTS idx_sg_sources_ws ON scoutgraph_sources(workspace_id, created_at DESC);

            CREATE TABLE IF NOT EXISTS scoutgraph_chunks (
              id TEXT PRIMARY KEY,
              workspace_id TEXT NOT NULL,
              source_id TEXT NOT NULL,
              source_code TEXT NOT NULL,
              title TEXT NOT NULL,
              domain_tag TEXT NOT NULL,
              published_date TEXT NOT NULL,
              chunk_index INTEGER NOT NULL,
              content TEXT NOT NULL,
              token_count INTEGER NOT NULL DEFAULT 0,
              embedding_json TEXT NOT NULL,
              is_seeded INTEGER NOT NULL DEFAULT 0,
              created_at TEXT NOT NULL,
              FOREIGN KEY (source_id) REFERENCES scoutgraph_sources(id) ON DELETE CASCADE,
              UNIQUE(workspace_id, source_id, chunk_index)
            );
            CREATE INDEX IF NOT EXISTS idx_sg_chunks_ws ON scoutgraph_chunks(workspace_id, source_id);

            CREATE TABLE IF NOT EXISTS scoutgraph_runs (
              run_id TEXT PRIMARY KEY,
              workspace_id TEXT NOT NULL,
              question TEXT NOT NULL,
              preset_key TEXT,
              status TEXT NOT NULL,
              engine_mode TEXT NOT NULL,
              raw_tokens INTEGER NOT NULL DEFAULT 0,
              handoff_tokens INTEGER NOT NULL DEFAULT 0,
              quarantine_ratio REAL NOT NULL DEFAULT 0.0,
              brief_claims_json TEXT NOT NULL DEFAULT '[]',
              citation_edges_json TEXT NOT NULL DEFAULT '[]',
              summary_markdown TEXT NOT NULL DEFAULT '',
              latency_ms INTEGER NOT NULL DEFAULT 0,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_sg_runs_ws ON scoutgraph_runs(workspace_id, created_at DESC);

            CREATE TABLE IF NOT EXISTS scoutgraph_branches (
              id TEXT PRIMARY KEY,
              workspace_id TEXT NOT NULL,
              run_id TEXT NOT NULL,
              branch_order INTEGER NOT NULL DEFAULT 0,
              angle TEXT NOT NULL,
              query TEXT NOT NULL,
              status TEXT NOT NULL,
              is_injected INTEGER NOT NULL DEFAULT 0,
              raw_tokens INTEGER NOT NULL DEFAULT 0,
              handoff_tokens INTEGER NOT NULL DEFAULT 0,
              quarantine_ratio REAL NOT NULL DEFAULT 0.0,
              evidence_cards_json TEXT NOT NULL DEFAULT '[]',
              error_message TEXT,
              latency_ms INTEGER NOT NULL DEFAULT 0,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL,
              FOREIGN KEY (run_id) REFERENCES scoutgraph_runs(run_id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_sg_branches_run ON scoutgraph_branches(workspace_id, run_id, branch_order ASC);

            CREATE TABLE IF NOT EXISTS scoutgraph_artifacts (
              id TEXT PRIMARY KEY,
              workspace_id TEXT NOT NULL,
              run_id TEXT NOT NULL,
              branch_id TEXT NOT NULL,
              source_id TEXT NOT NULL,
              chunk_id TEXT NOT NULL,
              source_title TEXT NOT NULL,
              domain_tag TEXT NOT NULL,
              raw_tokens INTEGER NOT NULL DEFAULT 0,
              raw_content TEXT NOT NULL,
              created_at TEXT NOT NULL,
              FOREIGN KEY (run_id) REFERENCES scoutgraph_runs(run_id) ON DELETE CASCADE,
              FOREIGN KEY (branch_id) REFERENCES scoutgraph_branches(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_sg_artifacts_run ON scoutgraph_artifacts(workspace_id, run_id, branch_id);

            CREATE TABLE IF NOT EXISTS scoutgraph_rate_limits (
              bucket_key TEXT PRIMARY KEY,
              window_start REAL NOT NULL,
              request_count INTEGER NOT NULL
            );
            """
        )
        self._conn.commit()

    def ensure_workspace_seeded(self, workspace_id: str) -> None:
        ws = validate_workspace_id(workspace_id)
        now = utc_now_iso()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO scoutgraph_workspaces (id, created_at, last_seen_at)
                VALUES (?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET last_seen_at = excluded.last_seen_at
                """,
                (ws, now, now),
            )
            existing = self._conn.execute(
                "SELECT COUNT(*) AS cnt FROM scoutgraph_sources WHERE workspace_id = ? AND is_seeded = 1",
                (ws,),
            ).fetchone()
            if existing and int(existing["cnt"]) >= len(SEED_SOURCES):
                self._conn.commit()
                return

            for item in SEED_SOURCES:
                source_id = _make_source_id(ws, item["source_code"])
                chunks, doc_emb, total_tokens = _build_source_chunks(
                    workspace_id=ws,
                    source_id=source_id,
                    source_code=item["source_code"],
                    title=item["title"],
                    domain_tag=item["domain_tag"],
                    published_date=item["published_date"],
                    content=item["content"],
                    is_seeded=True,
                )
                self._conn.execute(
                    """
                    INSERT OR IGNORE INTO scoutgraph_sources (
                      id, workspace_id, source_code, title, domain_tag, published_date, content,
                      source_url, chunk_count, token_count, is_seeded, is_custom, embedding_json, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, 1, 0, ?, ?)
                    """,
                    (
                        source_id,
                        ws,
                        item["source_code"],
                        item["title"],
                        item["domain_tag"],
                        item["published_date"],
                        item["content"],
                        len(chunks),
                        total_tokens,
                        json.dumps(doc_emb),
                        now,
                    ),
                )
                for chunk in chunks:
                    self._conn.execute(
                        """
                        INSERT OR IGNORE INTO scoutgraph_chunks (
                          id, workspace_id, source_id, source_code, title, domain_tag, published_date,
                          chunk_index, content, token_count, embedding_json, is_seeded, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                        """,
                        (
                            chunk["id"],
                            ws,
                            source_id,
                            chunk["source_code"],
                            chunk["title"],
                            chunk["domain_tag"],
                            chunk["published_date"],
                            chunk["chunk_index"],
                            chunk["content"],
                            chunk["token_count"],
                            json.dumps(chunk["embedding"]),
                            now,
                        ),
                    )
            self._conn.commit()

    def consume_rate_limit(self, bucket_key: str, limit: int, window_seconds: int) -> tuple[bool, int, int]:
        now = time.time()
        with self._lock:
            row = self._conn.execute(
                "SELECT window_start, request_count FROM scoutgraph_rate_limits WHERE bucket_key = ?",
                (bucket_key,),
            ).fetchone()
            if not row or (now - float(row["window_start"])) >= window_seconds:
                self._conn.execute(
                    """
                    INSERT INTO scoutgraph_rate_limits (bucket_key, window_start, request_count)
                    VALUES (?, ?, 1)
                    ON CONFLICT(bucket_key) DO UPDATE SET window_start = excluded.window_start, request_count = 1
                    """,
                    (bucket_key, now),
                )
                self._conn.commit()
                return True, max(0, limit - 1), 0

            new_count = int(row["request_count"]) + 1
            self._conn.execute(
                "UPDATE scoutgraph_rate_limits SET request_count = ? WHERE bucket_key = ?",
                (new_count, bucket_key),
            )
            self._conn.commit()
            if new_count > limit:
                retry_after = max(1, int(window_seconds - (now - float(row["window_start"]))))
                return False, 0, retry_after
            return True, max(0, limit - new_count), 0

    def list_sources(self, workspace_id: str, limit: int = 50, offset: int = 0) -> list[SourceRecord]:
        ws = validate_workspace_id(workspace_id)
        safe_limit = max(1, min(limit, 100))
        safe_offset = max(0, offset)
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM scoutgraph_sources
                WHERE workspace_id = ?
                ORDER BY is_custom DESC, created_at DESC
                LIMIT ? OFFSET ?
                """,
                (ws, safe_limit, safe_offset),
            ).fetchall()
        return [
            SourceRecord(
                id=r["id"],
                workspace_id=r["workspace_id"],
                source_code=r["source_code"],
                title=r["title"],
                domain_tag=r["domain_tag"],
                published_date=r["published_date"],
                content=r["content"],
                source_url=r["source_url"],
                chunk_count=int(r["chunk_count"]),
                token_count=int(r["token_count"]),
                is_seeded=bool(r["is_seeded"]),
                is_custom=bool(r["is_custom"]),
                created_at=r["created_at"],
            )
            for r in rows
        ]

    def create_source(
        self,
        workspace_id: str,
        title: str,
        domain_tag: str,
        published_date: str,
        content: str,
        source_url: str | None = None,
    ) -> SourceRecord:
        ws = validate_workspace_id(workspace_id)
        now = utc_now_iso()
        short_id = uuid.uuid4().hex[:6].upper()
        source_code = f"USR-{short_id}"
        source_id = _make_source_id(ws, source_code)
        chunks, doc_emb, total_tokens = _build_source_chunks(
            workspace_id=ws,
            source_id=source_id,
            source_code=source_code,
            title=title,
            domain_tag=domain_tag,
            published_date=published_date,
            content=content,
            is_seeded=False,
        )
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO scoutgraph_sources (
                  id, workspace_id, source_code, title, domain_tag, published_date, content,
                  source_url, chunk_count, token_count, is_seeded, is_custom, embedding_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 1, ?, ?)
                """,
                (
                    source_id,
                    ws,
                    source_code,
                    title,
                    domain_tag,
                    published_date,
                    content,
                    source_url,
                    len(chunks),
                    total_tokens,
                    json.dumps(doc_emb),
                    now,
                ),
            )
            for chunk in chunks:
                self._conn.execute(
                    """
                    INSERT INTO scoutgraph_chunks (
                      id, workspace_id, source_id, source_code, title, domain_tag, published_date,
                      chunk_index, content, token_count, embedding_json, is_seeded, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                    """,
                    (
                        chunk["id"],
                        ws,
                        source_id,
                        chunk["source_code"],
                        chunk["title"],
                        chunk["domain_tag"],
                        chunk["published_date"],
                        chunk["chunk_index"],
                        chunk["content"],
                        chunk["token_count"],
                        json.dumps(chunk["embedding"]),
                        now,
                    ),
                )
            self._conn.commit()
        return SourceRecord(
            id=source_id,
            workspace_id=ws,
            source_code=source_code,
            title=title,
            domain_tag=domain_tag,
            published_date=published_date,
            content=content,
            source_url=source_url,
            chunk_count=len(chunks),
            token_count=total_tokens,
            is_seeded=False,
            is_custom=True,
            created_at=now,
        )

    def delete_source(self, workspace_id: str, source_id: str) -> bool:
        ws = validate_workspace_id(workspace_id)
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM scoutgraph_sources WHERE workspace_id = ? AND id = ? AND is_custom = 1",
                (ws, source_id),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def hybrid_search(
        self, workspace_id: str, query_text: str, limit: int = MAX_CHUNKS_PER_BRANCH
    ) -> list[ChunkRecord]:
        ws = validate_workspace_id(workspace_id)
        safe_limit = max(1, min(limit, 20))
        q_emb = embed_text(query_text)
        q_kw = extract_keywords(query_text)
        q_lower = query_text.lower()
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM scoutgraph_chunks WHERE workspace_id = ?",
                (ws,),
            ).fetchall()
        if not rows:
            return []

        scored: list[tuple[sqlite3.Row, float, float]] = []
        for row in rows:
            emb = json.loads(row["embedding_json"])
            v_score = max(0.0, cosine_similarity(q_emb, emb))
            haystack = f"{row['source_code']} {row['title']} {row['domain_tag']} {row['content']}"
            h_kw = extract_keywords(haystack)
            overlap = (len(q_kw & h_kw) / len(q_kw)) if q_kw else 0.0
            code_boost = 1.0 if row["source_code"].lower() in q_lower else 0.0
            l_score = overlap + code_boost
            scored.append((row, v_score, l_score))

        vec_ranked = sorted(scored, key=lambda x: x[1], reverse=True)
        lex_ranked = sorted([x for x in scored if x[2] > 0.0], key=lambda x: x[2], reverse=True)

        k = 60.0
        rrf_map: dict[str, dict[str, Any]] = {}
        for rank, (row, v_score, l_score) in enumerate(vec_ranked[:40], start=1):
            rrf_map[row["id"]] = {
                "row": row,
                "v_score": v_score,
                "l_score": l_score,
                "rrf": 1.0 / (k + rank),
            }
        for rank, (row, v_score, l_score) in enumerate(lex_ranked[:40], start=1):
            entry = rrf_map.setdefault(
                row["id"],
                {"row": row, "v_score": v_score, "l_score": l_score, "rrf": 0.0},
            )
            entry["rrf"] += 1.0 / (k + rank)

        ordered = sorted(rrf_map.values(), key=lambda x: (x["rrf"], x["l_score"], x["v_score"]), reverse=True)
        return [
            ChunkRecord(
                id=item["row"]["id"],
                workspace_id=item["row"]["workspace_id"],
                source_id=item["row"]["source_id"],
                source_code=item["row"]["source_code"],
                title=item["row"]["title"],
                domain_tag=item["row"]["domain_tag"],
                published_date=item["row"]["published_date"],
                chunk_index=int(item["row"]["chunk_index"]),
                content=item["row"]["content"],
                token_count=int(item["row"]["token_count"]),
                is_seeded=bool(item["row"]["is_seeded"]),
                vector_score=round(float(item["v_score"]), 6),
                lexical_score=round(float(item["l_score"]), 6),
                rrf_score=round(float(item["rrf"]), 6),
            )
            for item in ordered[:safe_limit]
        ]

    def save_run(self, run: RunRecord) -> None:
        ws = validate_workspace_id(run.workspace_id)
        now = utc_now_iso()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO scoutgraph_runs (
                  run_id, workspace_id, question, preset_key, status, engine_mode,
                  raw_tokens, handoff_tokens, quarantine_ratio, brief_claims_json,
                  citation_edges_json, summary_markdown, latency_ms, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET
                  status = excluded.status,
                  engine_mode = excluded.engine_mode,
                  raw_tokens = excluded.raw_tokens,
                  handoff_tokens = excluded.handoff_tokens,
                  quarantine_ratio = excluded.quarantine_ratio,
                  brief_claims_json = excluded.brief_claims_json,
                  citation_edges_json = excluded.citation_edges_json,
                  summary_markdown = excluded.summary_markdown,
                  latency_ms = excluded.latency_ms,
                  updated_at = excluded.updated_at
                """,
                (
                    run.run_id,
                    ws,
                    run.question,
                    run.preset_key,
                    run.status,
                    run.engine_mode,
                    run.raw_tokens,
                    run.handoff_tokens,
                    run.quarantine_ratio,
                    json.dumps([c.model_dump() for c in run.brief_claims]),
                    json.dumps([e.model_dump() for e in run.citation_edges]),
                    run.summary_markdown,
                    run.latency_ms,
                    run.created_at or now,
                    now,
                ),
            )
            self._conn.commit()

    def save_branch(self, workspace_id: str, branch: BranchRecord) -> None:
        ws = validate_workspace_id(workspace_id)
        now = utc_now_iso()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO scoutgraph_branches (
                  id, workspace_id, run_id, branch_order, angle, query, status, is_injected,
                  raw_tokens, handoff_tokens, quarantine_ratio, evidence_cards_json,
                  error_message, latency_ms, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                  angle = excluded.angle,
                  query = excluded.query,
                  status = excluded.status,
                  raw_tokens = excluded.raw_tokens,
                  handoff_tokens = excluded.handoff_tokens,
                  quarantine_ratio = excluded.quarantine_ratio,
                  evidence_cards_json = excluded.evidence_cards_json,
                  error_message = excluded.error_message,
                  latency_ms = excluded.latency_ms,
                  updated_at = excluded.updated_at
                """,
                (
                    branch.id,
                    ws,
                    branch.run_id,
                    branch.branch_order,
                    branch.angle,
                    branch.query,
                    branch.status,
                    1 if branch.is_injected else 0,
                    branch.raw_tokens,
                    branch.handoff_tokens,
                    branch.quarantine_ratio,
                    json.dumps([c.model_dump() for c in branch.evidence_cards]),
                    branch.error_message,
                    branch.latency_ms,
                    branch.created_at or now,
                    now,
                ),
            )
            self._conn.commit()

    def save_artifacts(self, workspace_id: str, artifacts: list[ArtifactRecord]) -> None:
        if not artifacts:
            return
        ws = validate_workspace_id(workspace_id)
        now = utc_now_iso()
        with self._lock:
            for art in artifacts:
                self._conn.execute(
                    """
                    INSERT OR IGNORE INTO scoutgraph_artifacts (
                      id, workspace_id, run_id, branch_id, source_id, chunk_id,
                      source_title, domain_tag, raw_tokens, raw_content, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        art.id,
                        ws,
                        art.run_id,
                        art.branch_id,
                        art.source_id,
                        art.chunk_id,
                        art.source_title,
                        art.domain_tag,
                        art.raw_tokens,
                        art.raw_content,
                        art.created_at or now,
                    ),
                )
            self._conn.commit()

    def list_runs(self, workspace_id: str, limit: int = 25, offset: int = 0) -> list[RunRecord]:
        ws = validate_workspace_id(workspace_id)
        safe_limit = max(1, min(limit, 50))
        safe_offset = max(0, offset)
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM scoutgraph_runs
                WHERE workspace_id = ?
                ORDER BY created_at DESC
                LIMIT ? OFFSET ?
                """,
                (ws, safe_limit, safe_offset),
            ).fetchall()
        runs = [self._row_to_run(row, []) for row in rows]
        if not runs:
            return []
        run_ids = [r.run_id for r in runs]
        placeholders = ",".join("?" for _ in run_ids)
        with self._lock:
            b_rows = self._conn.execute(
                f"""
                SELECT * FROM scoutgraph_branches
                WHERE workspace_id = ? AND run_id IN ({placeholders})
                ORDER BY branch_order ASC, created_at ASC
                """,
                [ws, *run_ids],
            ).fetchall()
        grouped: dict[str, list[BranchRecord]] = {}
        for br in b_rows:
            grouped.setdefault(br["run_id"], []).append(self._row_to_branch(br))
        for run in runs:
            run.branches = grouped.get(run.run_id, [])
        return runs

    def get_branch_status(self, workspace_id: str, run_id: str, branch_id: str) -> str | None:
        ws = validate_workspace_id(workspace_id)
        with self._lock:
            row = self._conn.execute(
                "SELECT status FROM scoutgraph_branches WHERE workspace_id = ? AND run_id = ? AND id = ?",
                (ws, run_id, branch_id),
            ).fetchone()
        return str(row["status"]) if row else None

    def get_run(self, workspace_id: str, run_id: str) -> RunRecord | None:
        ws = validate_workspace_id(workspace_id)
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM scoutgraph_runs WHERE workspace_id = ? AND run_id = ?",
                (ws, run_id),
            ).fetchone()
            if not row:
                return None
            b_rows = self._conn.execute(
                """
                SELECT * FROM scoutgraph_branches
                WHERE workspace_id = ? AND run_id = ?
                ORDER BY branch_order ASC, created_at ASC
                """,
                (ws, run_id),
            ).fetchall()
        return self._row_to_run(row, [self._row_to_branch(br) for br in b_rows])

    def list_artifacts(self, workspace_id: str, run_id: str, limit: int = 80) -> list[ArtifactSummary]:
        ws = validate_workspace_id(workspace_id)
        safe_limit = max(1, min(limit, 200))
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM scoutgraph_artifacts
                WHERE workspace_id = ? AND run_id = ?
                ORDER BY created_at ASC
                LIMIT ?
                """,
                (ws, run_id, safe_limit),
            ).fetchall()
        return [
            ArtifactSummary(
                id=r["id"],
                run_id=r["run_id"],
                branch_id=r["branch_id"],
                source_id=r["source_id"],
                chunk_id=r["chunk_id"],
                source_title=r["source_title"],
                domain_tag=r["domain_tag"],
                raw_tokens=int(r["raw_tokens"]),
                preview=(r["raw_content"][:200] + "...") if len(r["raw_content"]) > 200 else r["raw_content"],
                created_at=r["created_at"],
            )
            for r in rows
        ]

    def delete_run(self, workspace_id: str, run_id: str) -> bool:
        ws = validate_workspace_id(workspace_id)
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM scoutgraph_runs WHERE workspace_id = ? AND run_id = ?",
                (ws, run_id),
            )
            self._conn.commit()
            return cur.rowcount > 0

    @staticmethod
    def _row_to_branch(row: sqlite3.Row) -> BranchRecord:
        return BranchRecord(
            id=row["id"],
            run_id=row["run_id"],
            branch_order=int(row["branch_order"]),
            angle=row["angle"],
            query=row["query"],
            status=row["status"],
            is_injected=bool(row["is_injected"]),
            raw_tokens=int(row["raw_tokens"]),
            handoff_tokens=int(row["handoff_tokens"]),
            quarantine_ratio=float(row["quarantine_ratio"]),
            evidence_cards=json.loads(row["evidence_cards_json"] or "[]"),
            error_message=row["error_message"],
            latency_ms=int(row["latency_ms"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _row_to_run(row: sqlite3.Row, branches: list[BranchRecord]) -> RunRecord:
        return RunRecord(
            run_id=row["run_id"],
            workspace_id=row["workspace_id"],
            question=row["question"],
            preset_key=row["preset_key"],
            status=row["status"],
            engine_mode=row["engine_mode"],
            raw_tokens=int(row["raw_tokens"]),
            handoff_tokens=int(row["handoff_tokens"]),
            quarantine_ratio=float(row["quarantine_ratio"]),
            brief_claims=json.loads(row["brief_claims_json"] or "[]"),
            citation_edges=json.loads(row["citation_edges_json"] or "[]"),
            summary_markdown=row["summary_markdown"] or "",
            branches=branches,
            latency_ms=int(row["latency_ms"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )


class SupabaseRestStorage:
    """Supabase PostgREST persistence with fail-closed RLS headers and pgvector RPC."""

    backend_name = "supabase"

    def __init__(self, supabase_url: str, anon_key: str) -> None:
        self.base_url = supabase_url.rstrip("/") + "/rest/v1"
        self.anon_key = anon_key
        self._seeded_cache: set[str] = set()
        self._cache_lock = threading.Lock()
        self._client = httpx.Client(
            timeout=10.0,
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
        )

    def close(self) -> None:
        self._client.close()

    def _headers(
        self,
        workspace_id: str | None = None,
        rl_bucket: str | None = None,
        prefer: str | None = None,
    ) -> dict[str, str]:
        headers = {
            "apikey": self.anon_key,
            "Authorization": f"Bearer {self.anon_key}",
            "Content-Type": "application/json",
        }
        if workspace_id:
            headers["x-scoutgraph-workspace-id"] = validate_workspace_id(workspace_id)
        if rl_bucket:
            headers["x-scoutgraph-rl-bucket"] = rl_bucket
        if prefer:
            headers["Prefer"] = prefer
        return headers

    def _request(
        self,
        method: str,
        path: str,
        *,
        workspace_id: str | None = None,
        rl_bucket: str | None = None,
        prefer: str | None = None,
        params: dict[str, Any] | None = None,
        json_body: Any = None,
    ) -> httpx.Response:
        url = f"{self.base_url}/{path.lstrip('/')}"
        headers = self._headers(workspace_id=workspace_id, rl_bucket=rl_bucket, prefer=prefer)
        last_exc: Exception | None = None
        for attempt in range(2):
            try:
                resp = self._client.request(method, url, headers=headers, params=params, json=json_body)
                if resp.status_code >= 500 and attempt == 0:
                    time.sleep(0.25)
                    continue
                resp.raise_for_status()
                return resp
            except httpx.HTTPError as exc:
                last_exc = exc
                if attempt == 0:
                    time.sleep(0.25)
                    continue
                raise
        raise RuntimeError(f"Supabase request failed: {last_exc}")

    def ensure_workspace_seeded(self, workspace_id: str) -> None:
        ws = validate_workspace_id(workspace_id)
        with self._cache_lock:
            if ws in self._seeded_cache:
                return
        now = utc_now_iso()
        self._request(
            "POST",
            "scoutgraph_workspaces",
            workspace_id=ws,
            prefer="resolution=merge-duplicates,return=minimal",
            json_body={"id": ws, "last_seen_at": now},
        )
        existing = self._request(
            "GET",
            "scoutgraph_sources",
            workspace_id=ws,
            params={"select": "source_code", "workspace_id": f"eq.{ws}", "is_seeded": "eq.true"},
        ).json()
        existing_codes = {row["source_code"] for row in existing}
        if len(existing_codes) < len(SEED_SOURCES):
            source_payloads: list[dict[str, Any]] = []
            chunk_payloads: list[dict[str, Any]] = []
            for item in SEED_SOURCES:
                if item["source_code"] in existing_codes:
                    continue
                source_id = _make_source_id(ws, item["source_code"])
                chunks, doc_emb, total_tokens = _build_source_chunks(
                    workspace_id=ws,
                    source_id=source_id,
                    source_code=item["source_code"],
                    title=item["title"],
                    domain_tag=item["domain_tag"],
                    published_date=item["published_date"],
                    content=item["content"],
                    is_seeded=True,
                )
                source_payloads.append(
                    {
                        "id": source_id,
                        "workspace_id": ws,
                        "source_code": item["source_code"],
                        "title": item["title"],
                        "domain_tag": item["domain_tag"],
                        "published_date": item["published_date"],
                        "content": item["content"],
                        "chunk_count": len(chunks),
                        "token_count": total_tokens,
                        "is_seeded": True,
                        "is_custom": False,
                        "embedding": vector_to_pg_literal(doc_emb),
                    }
                )
                for chunk in chunks:
                    chunk_payloads.append(
                        {
                            "id": chunk["id"],
                            "workspace_id": ws,
                            "source_id": source_id,
                            "source_code": chunk["source_code"],
                            "title": chunk["title"],
                            "domain_tag": chunk["domain_tag"],
                            "published_date": chunk["published_date"],
                            "chunk_index": chunk["chunk_index"],
                            "content": chunk["content"],
                            "token_count": chunk["token_count"],
                            "embedding": vector_to_pg_literal(chunk["embedding"]),
                            "is_seeded": True,
                        }
                    )
            if source_payloads:
                self._request(
                    "POST",
                    "scoutgraph_sources",
                    workspace_id=ws,
                    prefer="resolution=ignore-duplicates,return=minimal",
                    json_body=source_payloads,
                )
            if chunk_payloads:
                self._request(
                    "POST",
                    "scoutgraph_chunks",
                    workspace_id=ws,
                    prefer="resolution=ignore-duplicates,return=minimal",
                    json_body=chunk_payloads,
                )
        with self._cache_lock:
            self._seeded_cache.add(ws)

    def consume_rate_limit(self, bucket_key: str, limit: int, window_seconds: int) -> tuple[bool, int, int]:
        resp = self._request(
            "POST",
            "rpc/scoutgraph_consume_rate_limit",
            rl_bucket=bucket_key,
            json_body={
                "p_bucket_key": bucket_key,
                "p_limit": limit,
                "p_window_seconds": window_seconds,
            },
        )
        rows = resp.json()
        if not rows:
            return False, 0, window_seconds
        first = rows[0]
        return bool(first["allowed"]), int(first["remaining"]), int(first["retry_after_seconds"])

    def list_sources(self, workspace_id: str, limit: int = 50, offset: int = 0) -> list[SourceRecord]:
        ws = validate_workspace_id(workspace_id)
        safe_limit = max(1, min(limit, 100))
        safe_offset = max(0, offset)
        rows = self._request(
            "GET",
            "scoutgraph_sources",
            workspace_id=ws,
            params={
                "select": "id,workspace_id,source_code,title,domain_tag,published_date,content,source_url,chunk_count,token_count,is_seeded,is_custom,created_at",
                "workspace_id": f"eq.{ws}",
                "order": "is_custom.desc,created_at.desc",
                "limit": str(safe_limit),
                "offset": str(safe_offset),
            },
        ).json()
        return [SourceRecord(**row) for row in rows]

    def create_source(
        self,
        workspace_id: str,
        title: str,
        domain_tag: str,
        published_date: str,
        content: str,
        source_url: str | None = None,
    ) -> SourceRecord:
        ws = validate_workspace_id(workspace_id)
        short_id = uuid.uuid4().hex[:6].upper()
        source_code = f"USR-{short_id}"
        source_id = _make_source_id(ws, source_code)
        chunks, doc_emb, total_tokens = _build_source_chunks(
            workspace_id=ws,
            source_id=source_id,
            source_code=source_code,
            title=title,
            domain_tag=domain_tag,
            published_date=published_date,
            content=content,
            is_seeded=False,
        )
        now = utc_now_iso()
        self._request(
            "POST",
            "scoutgraph_sources",
            workspace_id=ws,
            prefer="return=minimal",
            json_body={
                "id": source_id,
                "workspace_id": ws,
                "source_code": source_code,
                "title": title,
                "domain_tag": domain_tag,
                "published_date": published_date,
                "content": content,
                "source_url": source_url,
                "chunk_count": len(chunks),
                "token_count": total_tokens,
                "is_seeded": False,
                "is_custom": True,
                "embedding": vector_to_pg_literal(doc_emb),
            },
        )
        self._request(
            "POST",
            "scoutgraph_chunks",
            workspace_id=ws,
            prefer="return=minimal",
            json_body=[
                {
                    "id": c["id"],
                    "workspace_id": ws,
                    "source_id": source_id,
                    "source_code": c["source_code"],
                    "title": c["title"],
                    "domain_tag": c["domain_tag"],
                    "published_date": c["published_date"],
                    "chunk_index": c["chunk_index"],
                    "content": c["content"],
                    "token_count": c["token_count"],
                    "embedding": vector_to_pg_literal(c["embedding"]),
                    "is_seeded": False,
                }
                for c in chunks
            ],
        )
        return SourceRecord(
            id=source_id,
            workspace_id=ws,
            source_code=source_code,
            title=title,
            domain_tag=domain_tag,
            published_date=published_date,
            content=content,
            source_url=source_url,
            chunk_count=len(chunks),
            token_count=total_tokens,
            is_seeded=False,
            is_custom=True,
            created_at=now,
        )

    def delete_source(self, workspace_id: str, source_id: str) -> bool:
        ws = validate_workspace_id(workspace_id)
        resp = self._request(
            "DELETE",
            "scoutgraph_sources",
            workspace_id=ws,
            prefer="return=representation",
            params={"workspace_id": f"eq.{ws}", "id": f"eq.{source_id}", "is_custom": "eq.true"},
        )
        return len(resp.json()) > 0

    def hybrid_search(
        self, workspace_id: str, query_text: str, limit: int = MAX_CHUNKS_PER_BRANCH
    ) -> list[ChunkRecord]:
        ws = validate_workspace_id(workspace_id)
        q_emb = embed_text(query_text)
        rows = self._request(
            "POST",
            "rpc/scoutgraph_hybrid_search",
            workspace_id=ws,
            json_body={
                "p_query_text": query_text,
                "p_query_embedding": vector_to_pg_literal(q_emb),
                "p_limit": max(1, min(limit, 20)),
                "p_rrf_k": 60,
            },
        ).json()
        return [
            ChunkRecord(
                id=r["id"],
                workspace_id=ws,
                source_id=r["source_id"],
                source_code=r["source_code"],
                title=r["title"],
                domain_tag=r["domain_tag"],
                published_date=r["published_date"],
                chunk_index=int(r["chunk_index"]),
                content=r["content"],
                token_count=int(r["token_count"]),
                vector_score=float(r["vector_score"]),
                lexical_score=float(r["lexical_score"]),
                rrf_score=float(r["rrf_score"]),
            )
            for r in rows
        ]

    def save_run(self, run: RunRecord) -> None:
        ws = validate_workspace_id(run.workspace_id)
        payload = {
            "run_id": run.run_id,
            "workspace_id": ws,
            "question": run.question,
            "preset_key": run.preset_key,
            "status": run.status,
            "engine_mode": run.engine_mode,
            "raw_tokens": run.raw_tokens,
            "handoff_tokens": run.handoff_tokens,
            "quarantine_ratio": run.quarantine_ratio,
            "brief_claims": [c.model_dump() for c in run.brief_claims],
            "citation_edges": [e.model_dump() for e in run.citation_edges],
            "summary_markdown": run.summary_markdown,
            "latency_ms": run.latency_ms,
            "updated_at": utc_now_iso(),
        }
        self._request(
            "POST",
            "scoutgraph_runs",
            workspace_id=ws,
            prefer="resolution=merge-duplicates,return=minimal",
            json_body=payload,
        )

    def save_branch(self, workspace_id: str, branch: BranchRecord) -> None:
        ws = validate_workspace_id(workspace_id)
        payload = {
            "id": branch.id,
            "workspace_id": ws,
            "run_id": branch.run_id,
            "branch_order": branch.branch_order,
            "angle": branch.angle,
            "query": branch.query,
            "status": branch.status,
            "is_injected": branch.is_injected,
            "raw_tokens": branch.raw_tokens,
            "handoff_tokens": branch.handoff_tokens,
            "quarantine_ratio": branch.quarantine_ratio,
            "evidence_cards": [c.model_dump() for c in branch.evidence_cards],
            "error_message": branch.error_message,
            "latency_ms": branch.latency_ms,
            "updated_at": utc_now_iso(),
        }
        self._request(
            "POST",
            "scoutgraph_branches",
            workspace_id=ws,
            prefer="resolution=merge-duplicates,return=minimal",
            json_body=payload,
        )

    def save_artifacts(self, workspace_id: str, artifacts: list[ArtifactRecord]) -> None:
        if not artifacts:
            return
        ws = validate_workspace_id(workspace_id)
        self._request(
            "POST",
            "scoutgraph_artifacts",
            workspace_id=ws,
            prefer="resolution=ignore-duplicates,return=minimal",
            json_body=[
                {
                    "id": a.id,
                    "workspace_id": ws,
                    "run_id": a.run_id,
                    "branch_id": a.branch_id,
                    "source_id": a.source_id,
                    "chunk_id": a.chunk_id,
                    "source_title": a.source_title,
                    "domain_tag": a.domain_tag,
                    "raw_tokens": a.raw_tokens,
                    "raw_content": a.raw_content,
                }
                for a in artifacts
            ],
        )

    def list_runs(self, workspace_id: str, limit: int = 25, offset: int = 0) -> list[RunRecord]:
        ws = validate_workspace_id(workspace_id)
        rows = self._request(
            "GET",
            "scoutgraph_runs",
            workspace_id=ws,
            params={
                "select": "*",
                "workspace_id": f"eq.{ws}",
                "order": "created_at.desc",
                "limit": str(max(1, min(limit, 50))),
                "offset": str(max(0, offset)),
            },
        ).json()
        runs = [RunRecord(**r, branches=[]) for r in rows]
        if not runs:
            return []
        safe_run_ids = [r.run_id for r in runs if RUN_ID_RE.match(r.run_id)]
        if not safe_run_ids:
            return runs
        run_ids_filter = ",".join(safe_run_ids)
        b_rows = self._request(
            "GET",
            "scoutgraph_branches",
            workspace_id=ws,
            params={
                "select": "*",
                "workspace_id": f"eq.{ws}",
                "run_id": f"in.({run_ids_filter})",
                "order": "branch_order.asc,created_at.asc",
            },
        ).json()
        grouped: dict[str, list[BranchRecord]] = {}
        for br in b_rows:
            grouped.setdefault(br["run_id"], []).append(BranchRecord(**br))
        for run in runs:
            run.branches = grouped.get(run.run_id, [])
        return runs

    def get_branch_status(self, workspace_id: str, run_id: str, branch_id: str) -> str | None:
        ws = validate_workspace_id(workspace_id)
        rows = self._request(
            "GET",
            "scoutgraph_branches",
            workspace_id=ws,
            params={
                "select": "status",
                "workspace_id": f"eq.{ws}",
                "run_id": f"eq.{run_id}",
                "id": f"eq.{branch_id}",
                "limit": "1",
            },
        ).json()
        if not rows:
            return None
        return str(rows[0]["status"])

    def get_run(self, workspace_id: str, run_id: str) -> RunRecord | None:
        ws = validate_workspace_id(workspace_id)
        rows = self._request(
            "GET",
            "scoutgraph_runs",
            workspace_id=ws,
            params={"select": "*", "workspace_id": f"eq.{ws}", "run_id": f"eq.{run_id}", "limit": "1"},
        ).json()
        if not rows:
            return None
        b_rows = self._request(
            "GET",
            "scoutgraph_branches",
            workspace_id=ws,
            params={
                "select": "*",
                "workspace_id": f"eq.{ws}",
                "run_id": f"eq.{run_id}",
                "order": "branch_order.asc,created_at.asc",
            },
        ).json()
        return RunRecord(**rows[0], branches=[BranchRecord(**br) for br in b_rows])

    def list_artifacts(self, workspace_id: str, run_id: str, limit: int = 80) -> list[ArtifactSummary]:
        ws = validate_workspace_id(workspace_id)
        rows = self._request(
            "GET",
            "scoutgraph_artifacts",
            workspace_id=ws,
            params={
                "select": "id,run_id,branch_id,source_id,chunk_id,source_title,domain_tag,raw_tokens,raw_content,created_at",
                "workspace_id": f"eq.{ws}",
                "run_id": f"eq.{run_id}",
                "order": "created_at.asc",
                "limit": str(max(1, min(limit, 200))),
            },
        ).json()
        return [
            ArtifactSummary(
                id=r["id"],
                run_id=r["run_id"],
                branch_id=r["branch_id"],
                source_id=r["source_id"],
                chunk_id=r["chunk_id"],
                source_title=r["source_title"],
                domain_tag=r["domain_tag"],
                raw_tokens=int(r["raw_tokens"]),
                preview=(r["raw_content"][:200] + "...") if len(r["raw_content"]) > 200 else r["raw_content"],
                created_at=r["created_at"],
            )
            for r in rows
        ]

    def delete_run(self, workspace_id: str, run_id: str) -> bool:
        ws = validate_workspace_id(workspace_id)
        resp = self._request(
            "DELETE",
            "scoutgraph_runs",
            workspace_id=ws,
            prefer="return=representation",
            params={"workspace_id": f"eq.{ws}", "run_id": f"eq.{run_id}"},
        )
        return len(resp.json()) > 0


StorageBackend = SQLiteStorage | SupabaseRestStorage

_storage_lock = threading.Lock()
_storage_instance: StorageBackend | None = None


def create_storage(settings: Settings | None = None) -> StorageBackend:
    cfg = settings or get_settings()
    if cfg.uses_supabase:
        log_event("storage_init", backend="supabase")
        return SupabaseRestStorage(cfg.supabase_url, cfg.supabase_anon_key)
    log_event("storage_init", backend="sqlite", path=cfg.sqlite_path)
    return SQLiteStorage(cfg.sqlite_path)


def get_storage() -> StorageBackend:
    global _storage_instance
    if _storage_instance is None:
        with _storage_lock:
            if _storage_instance is None:
                _storage_instance = create_storage()
    return _storage_instance


def set_storage_for_tests(storage: StorageBackend | None) -> None:
    global _storage_instance
    with _storage_lock:
        _storage_instance = storage
