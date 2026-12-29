# Documentation Index

- [ARCHITECTURE.md](ARCHITECTURE.md): System topology, storage layers, API endpoints, security boundaries, and failure isolation.
- [CONTEXT_QUARANTINE_AND_SEND.md](CONTEXT_QUARANTINE_AND_SEND.md): Token accounting formulas, LangGraph `Send()` fan-out and fan-in state machine, mid-flight steering semantics, and claim verification thresholds.
- [supabase_schema.sql](supabase_schema.sql): Idempotent PostgreSQL schema with `pgvector` HNSW indexes, `tsvector` GIN full-text search, evidence artifact store, fail-closed workspace RLS, and fixed-window rate limiting.
