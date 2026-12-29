-- scoutgraph isolated schema for PostgreSQL / Supabase
-- Features:
--   1. pgvector(384) HNSW cosine similarity index
--   2. tsvector GIN full-text search index
--   3. External evidence artifact store for Context Quarantine accounting
--   4. Hybrid pgvector + tsvector Reciprocal Rank Fusion (RRF) RPC
--   5. Atomic fixed-window rate limiting RPC
--   6. Fail-closed workspace-scoped Row-Level Security (RLS)
--   7. Strict SECURITY INVOKER functions (zero SECURITY DEFINER)

CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions;

-- Extract and validate workspace ID from PostgREST request headers (fail-closed)
CREATE OR REPLACE FUNCTION public.scoutgraph_current_workspace()
RETURNS text
LANGUAGE plpgsql
STABLE
SECURITY INVOKER
SET search_path = public, extensions
AS $$
DECLARE
  headers_raw text;
  ws_id text;
BEGIN
  headers_raw := current_setting('request.headers', true);
  IF headers_raw IS NULL OR btrim(headers_raw) = '' THEN
    RETURN NULL;
  END IF;
  ws_id := lower(btrim(coalesce(headers_raw::jsonb ->> 'x-scoutgraph-workspace-id', '')));
  IF ws_id ~ '^[a-z0-9][a-z0-9_-]{3,63}$' THEN
    RETURN ws_id;
  END IF;
  RETURN NULL;
EXCEPTION WHEN others THEN
  RETURN NULL;
END;
$$;

-- Extract scoped rate-limit bucket key from PostgREST request headers (fail-closed)
CREATE OR REPLACE FUNCTION public.scoutgraph_current_rl_bucket()
RETURNS text
LANGUAGE plpgsql
STABLE
SECURITY INVOKER
SET search_path = public, extensions
AS $$
DECLARE
  headers_raw text;
  bucket text;
BEGIN
  headers_raw := current_setting('request.headers', true);
  IF headers_raw IS NULL OR btrim(headers_raw) = '' THEN
    RETURN NULL;
  END IF;
  bucket := btrim(coalesce(headers_raw::jsonb ->> 'x-scoutgraph-rl-bucket', ''));
  IF bucket ~ '^[a-z0-9][a-z0-9:_-]{3,120}$' THEN
    RETURN bucket;
  END IF;
  RETURN NULL;
EXCEPTION WHEN others THEN
  RETURN NULL;
END;
$$;

-- 1. Visitor / team workspace registry
CREATE TABLE IF NOT EXISTS public.scoutgraph_workspaces (
  id text PRIMARY KEY CHECK (id ~ '^[a-z0-9][a-z0-9_-]{3,63}$'),
  created_at timestamptz NOT NULL DEFAULT now(),
  last_seen_at timestamptz NOT NULL DEFAULT now()
);

-- 2. Research corpus sources (seeded dossiers + user uploads)
CREATE TABLE IF NOT EXISTS public.scoutgraph_sources (
  id text PRIMARY KEY,
  workspace_id text NOT NULL CHECK (workspace_id ~ '^[a-z0-9][a-z0-9_-]{3,63}$'),
  source_code text NOT NULL,
  title text NOT NULL,
  domain_tag text NOT NULL,
  published_date text NOT NULL DEFAULT '2026-01-01',
  content text NOT NULL,
  source_url text,
  chunk_count integer NOT NULL DEFAULT 0 CHECK (chunk_count >= 0),
  token_count integer NOT NULL DEFAULT 0 CHECK (token_count >= 0),
  is_seeded boolean NOT NULL DEFAULT false,
  is_custom boolean NOT NULL DEFAULT false,
  embedding extensions.vector(384) NOT NULL,
  tsv tsvector GENERATED ALWAYS AS (
    setweight(to_tsvector('simple', coalesce(source_code, '')), 'A') ||
    setweight(to_tsvector('english', coalesce(title, '') || ' ' || coalesce(domain_tag, '')), 'B') ||
    setweight(to_tsvector('english', coalesce(content, '')), 'C')
  ) STORED,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (workspace_id, source_code)
);

CREATE INDEX IF NOT EXISTS idx_scoutgraph_sources_ws_created
  ON public.scoutgraph_sources (workspace_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_scoutgraph_sources_hnsw
  ON public.scoutgraph_sources
  USING hnsw (embedding extensions.vector_cosine_ops)
  WITH (m = 16, ef_construction = 64);

CREATE INDEX IF NOT EXISTS idx_scoutgraph_sources_tsv
  ON public.scoutgraph_sources
  USING gin (tsv);

-- 3. Chunked passages for verbatim quote retrieval
CREATE TABLE IF NOT EXISTS public.scoutgraph_chunks (
  id text PRIMARY KEY,
  workspace_id text NOT NULL CHECK (workspace_id ~ '^[a-z0-9][a-z0-9_-]{3,63}$'),
  source_id text NOT NULL REFERENCES public.scoutgraph_sources(id) ON DELETE CASCADE,
  source_code text NOT NULL,
  title text NOT NULL,
  domain_tag text NOT NULL,
  published_date text NOT NULL DEFAULT '2026-01-01',
  chunk_index integer NOT NULL CHECK (chunk_index >= 0),
  content text NOT NULL,
  token_count integer NOT NULL DEFAULT 0 CHECK (token_count >= 0),
  embedding extensions.vector(384) NOT NULL,
  tsv tsvector GENERATED ALWAYS AS (
    setweight(to_tsvector('simple', coalesce(source_code, '')), 'A') ||
    setweight(to_tsvector('english', coalesce(title, '') || ' ' || coalesce(domain_tag, '')), 'B') ||
    setweight(to_tsvector('english', coalesce(content, '')), 'C')
  ) STORED,
  is_seeded boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (workspace_id, source_id, chunk_index)
);

CREATE INDEX IF NOT EXISTS idx_scoutgraph_chunks_ws_source
  ON public.scoutgraph_chunks (workspace_id, source_id);

CREATE INDEX IF NOT EXISTS idx_scoutgraph_chunks_hnsw
  ON public.scoutgraph_chunks
  USING hnsw (embedding extensions.vector_cosine_ops)
  WITH (m = 16, ef_construction = 64);

CREATE INDEX IF NOT EXISTS idx_scoutgraph_chunks_tsv
  ON public.scoutgraph_chunks
  USING gin (tsv);

-- 4. Deep-research runs
CREATE TABLE IF NOT EXISTS public.scoutgraph_runs (
  run_id text PRIMARY KEY,
  workspace_id text NOT NULL CHECK (workspace_id ~ '^[a-z0-9][a-z0-9_-]{3,63}$'),
  question text NOT NULL,
  preset_key text,
  status text NOT NULL CHECK (status IN ('PLANNING', 'RUNNING', 'COMPLETED', 'FAILED')),
  engine_mode text NOT NULL DEFAULT 'deterministic',
  raw_tokens integer NOT NULL DEFAULT 0 CHECK (raw_tokens >= 0),
  handoff_tokens integer NOT NULL DEFAULT 0 CHECK (handoff_tokens >= 0),
  quarantine_ratio double precision NOT NULL DEFAULT 0.0 CHECK (quarantine_ratio >= 0.0 AND quarantine_ratio <= 1.0),
  brief_claims jsonb NOT NULL DEFAULT '[]'::jsonb,
  citation_edges jsonb NOT NULL DEFAULT '[]'::jsonb,
  summary_markdown text NOT NULL DEFAULT '',
  latency_ms integer NOT NULL DEFAULT 0 CHECK (latency_ms >= 0),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_scoutgraph_runs_ws_created
  ON public.scoutgraph_runs (workspace_id, created_at DESC);

-- 5. Parallel subagent branches per run
CREATE TABLE IF NOT EXISTS public.scoutgraph_branches (
  id text PRIMARY KEY,
  workspace_id text NOT NULL CHECK (workspace_id ~ '^[a-z0-9][a-z0-9_-]{3,63}$'),
  run_id text NOT NULL REFERENCES public.scoutgraph_runs(run_id) ON DELETE CASCADE,
  branch_order integer NOT NULL DEFAULT 0 CHECK (branch_order >= 0),
  angle text NOT NULL,
  query text NOT NULL,
  status text NOT NULL CHECK (status IN ('QUEUED', 'RUNNING', 'COMPLETED', 'NO_EVIDENCE', 'FAILED', 'CANCELLED_BY_USER')),
  is_injected boolean NOT NULL DEFAULT false,
  raw_tokens integer NOT NULL DEFAULT 0 CHECK (raw_tokens >= 0),
  handoff_tokens integer NOT NULL DEFAULT 0 CHECK (handoff_tokens >= 0),
  quarantine_ratio double precision NOT NULL DEFAULT 0.0 CHECK (quarantine_ratio >= 0.0 AND quarantine_ratio <= 1.0),
  evidence_cards jsonb NOT NULL DEFAULT '[]'::jsonb,
  error_message text,
  latency_ms integer NOT NULL DEFAULT 0 CHECK (latency_ms >= 0),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_scoutgraph_branches_ws_run
  ON public.scoutgraph_branches (workspace_id, run_id, branch_order ASC);

-- 6. External Evidence Artifact Store (keeps raw retrieved text outside synthesizer context)
CREATE TABLE IF NOT EXISTS public.scoutgraph_artifacts (
  id text PRIMARY KEY,
  workspace_id text NOT NULL CHECK (workspace_id ~ '^[a-z0-9][a-z0-9_-]{3,63}$'),
  run_id text NOT NULL REFERENCES public.scoutgraph_runs(run_id) ON DELETE CASCADE,
  branch_id text NOT NULL REFERENCES public.scoutgraph_branches(id) ON DELETE CASCADE,
  source_id text NOT NULL,
  chunk_id text NOT NULL,
  source_title text NOT NULL,
  domain_tag text NOT NULL,
  raw_tokens integer NOT NULL DEFAULT 0 CHECK (raw_tokens >= 0),
  raw_content text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_scoutgraph_artifacts_ws_run
  ON public.scoutgraph_artifacts (workspace_id, run_id, branch_id);

-- 7. Fixed-window atomic rate limiter table
CREATE TABLE IF NOT EXISTS public.scoutgraph_rate_limits (
  bucket_key text PRIMARY KEY CHECK (bucket_key ~ '^[a-z0-9][a-z0-9:_-]{3,120}$'),
  window_start timestamptz NOT NULL DEFAULT now(),
  request_count integer NOT NULL DEFAULT 1 CHECK (request_count >= 0)
);

-- Enable Row-Level Security on all scoutgraph_* tables
ALTER TABLE public.scoutgraph_workspaces ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.scoutgraph_sources ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.scoutgraph_chunks ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.scoutgraph_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.scoutgraph_branches ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.scoutgraph_artifacts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.scoutgraph_rate_limits ENABLE ROW LEVEL SECURITY;

-- Fail-closed RLS policies scoped to x-scoutgraph-workspace-id header
CREATE POLICY scoutgraph_workspaces_select ON public.scoutgraph_workspaces
  FOR SELECT TO anon, authenticated
  USING (id = public.scoutgraph_current_workspace());

CREATE POLICY scoutgraph_workspaces_insert ON public.scoutgraph_workspaces
  FOR INSERT TO anon, authenticated
  WITH CHECK (id = public.scoutgraph_current_workspace());

CREATE POLICY scoutgraph_workspaces_update ON public.scoutgraph_workspaces
  FOR UPDATE TO anon, authenticated
  USING (id = public.scoutgraph_current_workspace())
  WITH CHECK (id = public.scoutgraph_current_workspace());

CREATE POLICY scoutgraph_sources_select ON public.scoutgraph_sources
  FOR SELECT TO anon, authenticated
  USING (workspace_id = public.scoutgraph_current_workspace());

CREATE POLICY scoutgraph_sources_insert ON public.scoutgraph_sources
  FOR INSERT TO anon, authenticated
  WITH CHECK (workspace_id = public.scoutgraph_current_workspace());

CREATE POLICY scoutgraph_sources_update ON public.scoutgraph_sources
  FOR UPDATE TO anon, authenticated
  USING (workspace_id = public.scoutgraph_current_workspace())
  WITH CHECK (workspace_id = public.scoutgraph_current_workspace());

CREATE POLICY scoutgraph_sources_delete ON public.scoutgraph_sources
  FOR DELETE TO anon, authenticated
  USING (workspace_id = public.scoutgraph_current_workspace());

CREATE POLICY scoutgraph_chunks_select ON public.scoutgraph_chunks
  FOR SELECT TO anon, authenticated
  USING (workspace_id = public.scoutgraph_current_workspace());

CREATE POLICY scoutgraph_chunks_insert ON public.scoutgraph_chunks
  FOR INSERT TO anon, authenticated
  WITH CHECK (workspace_id = public.scoutgraph_current_workspace());

CREATE POLICY scoutgraph_chunks_delete ON public.scoutgraph_chunks
  FOR DELETE TO anon, authenticated
  USING (workspace_id = public.scoutgraph_current_workspace());

CREATE POLICY scoutgraph_runs_select ON public.scoutgraph_runs
  FOR SELECT TO anon, authenticated
  USING (workspace_id = public.scoutgraph_current_workspace());

CREATE POLICY scoutgraph_runs_insert ON public.scoutgraph_runs
  FOR INSERT TO anon, authenticated
  WITH CHECK (workspace_id = public.scoutgraph_current_workspace());

CREATE POLICY scoutgraph_runs_update ON public.scoutgraph_runs
  FOR UPDATE TO anon, authenticated
  USING (workspace_id = public.scoutgraph_current_workspace())
  WITH CHECK (workspace_id = public.scoutgraph_current_workspace());

CREATE POLICY scoutgraph_runs_delete ON public.scoutgraph_runs
  FOR DELETE TO anon, authenticated
  USING (workspace_id = public.scoutgraph_current_workspace());

CREATE POLICY scoutgraph_branches_select ON public.scoutgraph_branches
  FOR SELECT TO anon, authenticated
  USING (workspace_id = public.scoutgraph_current_workspace());

CREATE POLICY scoutgraph_branches_insert ON public.scoutgraph_branches
  FOR INSERT TO anon, authenticated
  WITH CHECK (workspace_id = public.scoutgraph_current_workspace());

CREATE POLICY scoutgraph_branches_update ON public.scoutgraph_branches
  FOR UPDATE TO anon, authenticated
  USING (workspace_id = public.scoutgraph_current_workspace())
  WITH CHECK (workspace_id = public.scoutgraph_current_workspace());

CREATE POLICY scoutgraph_branches_delete ON public.scoutgraph_branches
  FOR DELETE TO anon, authenticated
  USING (workspace_id = public.scoutgraph_current_workspace());

CREATE POLICY scoutgraph_artifacts_select ON public.scoutgraph_artifacts
  FOR SELECT TO anon, authenticated
  USING (workspace_id = public.scoutgraph_current_workspace());

CREATE POLICY scoutgraph_artifacts_insert ON public.scoutgraph_artifacts
  FOR INSERT TO anon, authenticated
  WITH CHECK (workspace_id = public.scoutgraph_current_workspace());

CREATE POLICY scoutgraph_artifacts_delete ON public.scoutgraph_artifacts
  FOR DELETE TO anon, authenticated
  USING (workspace_id = public.scoutgraph_current_workspace());

CREATE POLICY scoutgraph_rate_limits_select ON public.scoutgraph_rate_limits
  FOR SELECT TO anon, authenticated
  USING (bucket_key = public.scoutgraph_current_rl_bucket());

CREATE POLICY scoutgraph_rate_limits_insert ON public.scoutgraph_rate_limits
  FOR INSERT TO anon, authenticated
  WITH CHECK (bucket_key = public.scoutgraph_current_rl_bucket());

CREATE POLICY scoutgraph_rate_limits_update ON public.scoutgraph_rate_limits
  FOR UPDATE TO anon, authenticated
  USING (bucket_key = public.scoutgraph_current_rl_bucket())
  WITH CHECK (bucket_key = public.scoutgraph_current_rl_bucket());

-- Hybrid pgvector + tsvector Reciprocal Rank Fusion (RRF) search over chunks
CREATE OR REPLACE FUNCTION public.scoutgraph_hybrid_search(
  p_query_text text,
  p_query_embedding text,
  p_limit integer DEFAULT 6,
  p_rrf_k integer DEFAULT 60
)
RETURNS TABLE (
  id text,
  source_id text,
  source_code text,
  title text,
  domain_tag text,
  published_date text,
  chunk_index integer,
  content text,
  token_count integer,
  vector_score double precision,
  lexical_score double precision,
  rrf_score double precision
)
LANGUAGE plpgsql
STABLE
SECURITY INVOKER
SET search_path = public, extensions
AS $$
DECLARE
  ws_id text;
  q_vec extensions.vector(384);
  ts_q tsquery;
  clean_query text;
  safe_limit integer;
  safe_k double precision;
BEGIN
  ws_id := public.scoutgraph_current_workspace();
  IF ws_id IS NULL THEN
    RETURN;
  END IF;
  clean_query := btrim(coalesce(p_query_text, ''));
  q_vec := p_query_embedding::extensions.vector(384);
  safe_limit := least(greatest(coalesce(p_limit, 6), 1), 20);
  safe_k := least(greatest(coalesce(p_rrf_k, 60), 1), 200)::double precision;

  IF clean_query <> '' THEN
    SELECT array_to_string(array_agg(DISTINCT lex), ' | ')::tsquery
      INTO ts_q
    FROM unnest(tsvector_to_array(to_tsvector('english', clean_query))) AS lex
    WHERE lex ~ '^[a-z0-9]+$';
  END IF;

  RETURN QUERY
  WITH scoped AS (
    SELECT c.*
    FROM public.scoutgraph_chunks c
    WHERE c.workspace_id = ws_id
  ),
  vec_ranked AS (
    SELECT
      s.id,
      (1.0 - (s.embedding <=> q_vec))::double precision AS v_score,
      row_number() OVER (ORDER BY s.embedding <=> q_vec ASC) AS v_rank
    FROM scoped s
    ORDER BY s.embedding <=> q_vec ASC
    LIMIT 40
  ),
  lex_ranked AS (
    SELECT
      s.id,
      (
        CASE WHEN clean_query <> '' AND position(lower(s.source_code) IN lower(clean_query)) > 0 THEN 3.0 ELSE 0.0 END +
        CASE WHEN ts_q IS NOT NULL THEN ts_rank_cd(s.tsv, ts_q)::double precision ELSE 0.0 END
      ) AS l_score,
      row_number() OVER (
        ORDER BY (
          CASE WHEN clean_query <> '' AND position(lower(s.source_code) IN lower(clean_query)) > 0 THEN 3.0 ELSE 0.0 END +
          CASE WHEN ts_q IS NOT NULL THEN ts_rank_cd(s.tsv, ts_q)::double precision ELSE 0.0 END
        ) DESC, s.chunk_index ASC
      ) AS l_rank
    FROM scoped s
    WHERE (
      clean_query <> '' AND (
        position(lower(s.source_code) IN lower(clean_query)) > 0
        OR (ts_q IS NOT NULL AND s.tsv @@ ts_q)
      )
    )
    LIMIT 40
  ),
  fused AS (
    SELECT
      coalesce(v.id, l.id) AS id,
      coalesce(v.v_score, 0.0) AS vector_score,
      coalesce(l.l_score, 0.0) AS lexical_score,
      (coalesce(1.0 / (safe_k + v.v_rank), 0.0) + coalesce(1.0 / (safe_k + l.l_rank), 0.0)) AS rrf_score
    FROM vec_ranked v
    FULL OUTER JOIN lex_ranked l ON v.id = l.id
  )
  SELECT
    s.id,
    s.source_id,
    s.source_code,
    s.title,
    s.domain_tag,
    s.published_date,
    s.chunk_index,
    s.content,
    s.token_count,
    round(f.vector_score::numeric, 6)::double precision AS vector_score,
    round(f.lexical_score::numeric, 6)::double precision AS lexical_score,
    round(f.rrf_score::numeric, 6)::double precision AS rrf_score
  FROM fused f
  JOIN scoped s ON s.id = f.id
  ORDER BY f.rrf_score DESC, f.vector_score DESC
  LIMIT safe_limit;
END;
$$;

-- Atomic fixed-window rate limiter RPC scoped by x-scoutgraph-rl-bucket
CREATE OR REPLACE FUNCTION public.scoutgraph_consume_rate_limit(
  p_bucket_key text,
  p_limit integer DEFAULT 60,
  p_window_seconds integer DEFAULT 60
)
RETURNS TABLE (
  allowed boolean,
  remaining integer,
  retry_after_seconds integer
)
LANGUAGE plpgsql
VOLATILE
SECURITY INVOKER
SET search_path = public, extensions
AS $$
DECLARE
  active_bucket text;
  now_ts timestamptz := now();
  win_interval interval;
  rec public.scoutgraph_rate_limits%ROWTYPE;
BEGIN
  active_bucket := public.scoutgraph_current_rl_bucket();
  IF active_bucket IS NULL OR active_bucket <> btrim(coalesce(p_bucket_key, '')) THEN
    RETURN QUERY SELECT false, 0, greatest(1, coalesce(p_window_seconds, 60));
    RETURN;
  END IF;

  win_interval := make_interval(secs => greatest(1, coalesce(p_window_seconds, 60)));

  INSERT INTO public.scoutgraph_rate_limits AS rl (bucket_key, window_start, request_count)
  VALUES (active_bucket, now_ts, 1)
  ON CONFLICT (bucket_key) DO UPDATE SET
    request_count = CASE
      WHEN rl.window_start + win_interval <= now_ts THEN 1
      ELSE rl.request_count + 1
    END,
    window_start = CASE
      WHEN rl.window_start + win_interval <= now_ts THEN now_ts
      ELSE rl.window_start
    END
  RETURNING * INTO rec;

  IF rec.request_count > p_limit THEN
    RETURN QUERY SELECT
      false,
      0,
      greatest(1, ceil(extract(epoch FROM ((rec.window_start + win_interval) - now_ts)))::integer);
  ELSE
    RETURN QUERY SELECT
      true,
      greatest(0, p_limit - rec.request_count),
      0;
  END IF;
END;
$$;

GRANT USAGE ON SCHEMA public TO anon, authenticated;
GRANT SELECT, INSERT, UPDATE ON public.scoutgraph_workspaces TO anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.scoutgraph_sources TO anon, authenticated;
GRANT SELECT, INSERT, DELETE ON public.scoutgraph_chunks TO anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.scoutgraph_runs TO anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.scoutgraph_branches TO anon, authenticated;
GRANT SELECT, INSERT, DELETE ON public.scoutgraph_artifacts TO anon, authenticated;
GRANT SELECT, INSERT, UPDATE ON public.scoutgraph_rate_limits TO anon, authenticated;
GRANT EXECUTE ON FUNCTION public.scoutgraph_current_workspace() TO anon, authenticated;
GRANT EXECUTE ON FUNCTION public.scoutgraph_current_rl_bucket() TO anon, authenticated;
GRANT EXECUTE ON FUNCTION public.scoutgraph_hybrid_search(text, text, integer, integer) TO anon, authenticated;
GRANT EXECUTE ON FUNCTION public.scoutgraph_consume_rate_limit(text, integer, integer) TO anon, authenticated;
