export type BranchStatus =
  | "QUEUED"
  | "RUNNING"
  | "COMPLETED"
  | "NO_EVIDENCE"
  | "FAILED"
  | "CANCELLED_BY_USER";

export type RunStatus = "PLANNING" | "RUNNING" | "COMPLETED" | "FAILED";
export type ClaimStatus = "VERIFIED" | "PARTIAL" | "PRUNED";

export interface EvidenceCard {
  id: string;
  branch_id: string;
  angle: string;
  source_id: string;
  source_code: string;
  doc_title: string;
  domain_tag: string;
  published_date: string;
  chunk_id: string;
  chunk_index: number;
  claim: string;
  verbatim_quote: string;
  confidence: number;
  token_count: number;
}

export interface ArtifactSummary {
  id: string;
  run_id: string;
  branch_id: string;
  source_id: string;
  chunk_id: string;
  source_title: string;
  domain_tag: string;
  raw_tokens: number;
  preview: string;
  created_at: string;
}

export interface BriefClaim {
  id: string;
  order: number;
  text: string;
  status: ClaimStatus;
  overlap_score: number;
  numeric_match: boolean;
  matched_numbers: string[];
  unmatched_numbers: string[];
  evidence_card_ids: string[];
  branch_ids: string[];
  reason: string;
  section: string;
}

export interface CitationEdge {
  id: string;
  claim_id: string;
  evidence_card_id: string;
  branch_id: string;
  source_id: string;
  chunk_id: string;
  overlap_score: number;
  status: ClaimStatus;
}

export interface BranchRecord {
  id: string;
  run_id: string;
  branch_order: number;
  angle: string;
  query: string;
  status: BranchStatus;
  is_injected: boolean;
  raw_tokens: number;
  handoff_tokens: number;
  quarantine_ratio: number;
  evidence_cards: EvidenceCard[];
  error_message?: string | null;
  latency_ms: number;
  created_at?: string;
  updated_at?: string;
}

export interface RunRecord {
  run_id: string;
  workspace_id: string;
  question: string;
  preset_key?: string | null;
  status: RunStatus;
  engine_mode: string;
  raw_tokens: number;
  handoff_tokens: number;
  quarantine_ratio: number;
  brief_claims: BriefClaim[];
  citation_edges: CitationEdge[];
  summary_markdown: string;
  branches: BranchRecord[];
  latency_ms: number;
  created_at: string;
  updated_at: string;
}

export interface SourceRecord {
  id: string;
  workspace_id: string;
  source_code: string;
  title: string;
  domain_tag: string;
  published_date: string;
  content: string;
  source_url?: string | null;
  chunk_count: number;
  token_count: number;
  is_seeded: boolean;
  is_custom: boolean;
  created_at: string;
}

export interface PresetQuery {
  key: string;
  title: string;
  domain: string;
  question: string;
  suggested_angles: string[];
}

export interface HealthInfo {
  status: string;
  version: string;
  storage_backend: string;
  langgraph_version: string;
  llm_provider: string;
  max_branches: number;
  url_ingest_enabled: boolean;
}
