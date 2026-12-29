"""Pydantic v2 domain models and API contracts for scoutgraph."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from scoutgraph.config import (
    MAX_ANGLE_CHARS,
    MAX_CLAIM_CHARS,
    MAX_QUESTION_CHARS,
    MAX_QUOTE_CHARS,
    MAX_SOURCE_CHARS,
    MAX_SOURCE_TITLE_CHARS,
)

BranchStatus = Literal[
    "QUEUED",
    "RUNNING",
    "COMPLETED",
    "NO_EVIDENCE",
    "FAILED",
    "CANCELLED_BY_USER",
]
RunStatus = Literal["PLANNING", "RUNNING", "COMPLETED", "FAILED"]
ClaimStatus = Literal["VERIFIED", "PARTIAL", "PRUNED"]


class SubTask(BaseModel):
    id: str
    angle: str = Field(..., min_length=2, max_length=MAX_ANGLE_CHARS)
    search_query: str = Field(..., min_length=2, max_length=MAX_ANGLE_CHARS)
    branch_order: int = Field(default=0, ge=0)
    is_injected: bool = False


class EvidenceCard(BaseModel):
    id: str
    branch_id: str
    angle: str
    source_id: str
    source_code: str
    doc_title: str
    domain_tag: str
    published_date: str
    chunk_id: str
    chunk_index: int = 0
    claim: str
    verbatim_quote: str = Field(..., max_length=MAX_QUOTE_CHARS)
    confidence: float = Field(..., ge=0.0, le=1.0)
    token_count: int = Field(default=0, ge=0)


class ArtifactRecord(BaseModel):
    id: str
    run_id: str
    branch_id: str
    source_id: str
    chunk_id: str
    source_title: str
    domain_tag: str
    raw_tokens: int = Field(default=0, ge=0)
    raw_content: str
    created_at: str = ""


class ArtifactSummary(BaseModel):
    id: str
    run_id: str
    branch_id: str
    source_id: str
    chunk_id: str
    source_title: str
    domain_tag: str
    raw_tokens: int = Field(default=0, ge=0)
    preview: str
    created_at: str = ""


class BriefClaim(BaseModel):
    id: str
    order: int = 0
    text: str
    status: ClaimStatus
    overlap_score: float = Field(default=0.0, ge=0.0, le=1.0)
    numeric_match: bool = True
    matched_numbers: list[str] = Field(default_factory=list)
    unmatched_numbers: list[str] = Field(default_factory=list)
    evidence_card_ids: list[str] = Field(default_factory=list)
    branch_ids: list[str] = Field(default_factory=list)
    reason: str = ""
    section: str = "Findings"


class CitationEdge(BaseModel):
    id: str
    claim_id: str
    evidence_card_id: str
    branch_id: str
    source_id: str
    chunk_id: str
    overlap_score: float = Field(default=0.0, ge=0.0, le=1.0)
    status: ClaimStatus


class BranchRecord(BaseModel):
    id: str
    run_id: str
    branch_order: int = 0
    angle: str
    query: str
    status: BranchStatus = "QUEUED"
    is_injected: bool = False
    raw_tokens: int = 0
    handoff_tokens: int = 0
    quarantine_ratio: float = 0.0
    evidence_cards: list[EvidenceCard] = Field(default_factory=list)
    error_message: str | None = None
    latency_ms: int = 0
    created_at: str = ""
    updated_at: str = ""


class RunRecord(BaseModel):
    run_id: str
    workspace_id: str
    question: str
    preset_key: str | None = None
    status: RunStatus = "PLANNING"
    engine_mode: str = "deterministic"
    raw_tokens: int = 0
    handoff_tokens: int = 0
    quarantine_ratio: float = 0.0
    brief_claims: list[BriefClaim] = Field(default_factory=list)
    citation_edges: list[CitationEdge] = Field(default_factory=list)
    summary_markdown: str = ""
    branches: list[BranchRecord] = Field(default_factory=list)
    latency_ms: int = 0
    created_at: str = ""
    updated_at: str = ""


class SourceRecord(BaseModel):
    id: str
    workspace_id: str
    source_code: str
    title: str
    domain_tag: str
    published_date: str
    content: str
    source_url: str | None = None
    chunk_count: int = 0
    token_count: int = 0
    is_seeded: bool = False
    is_custom: bool = False
    created_at: str = ""


class ChunkRecord(BaseModel):
    id: str
    workspace_id: str
    source_id: str
    source_code: str
    title: str
    domain_tag: str
    published_date: str
    chunk_index: int
    content: str
    token_count: int
    is_seeded: bool = False
    vector_score: float = 0.0
    lexical_score: float = 0.0
    rrf_score: float = 0.0


class PresetQuery(BaseModel):
    key: str
    title: str
    domain: str
    question: str
    suggested_angles: list[str]


class CreateRunRequest(BaseModel):
    question: str = Field(..., min_length=8, max_length=MAX_QUESTION_CHARS)
    preset_key: str | None = Field(default=None, max_length=64)
    include_draft_stress_claim: bool = Field(default=True)

    @field_validator("question")
    @classmethod
    def clean_question(cls, value: str) -> str:
        cleaned = " ".join(value.strip().split())
        if len(cleaned) < 8:
            raise ValueError("Question must be at least 8 characters.")
        return cleaned


class InjectBranchRequest(BaseModel):
    angle: str = Field(..., min_length=3, max_length=MAX_ANGLE_CHARS)
    query: str | None = Field(default=None, max_length=MAX_ANGLE_CHARS)

    @field_validator("angle")
    @classmethod
    def clean_angle(cls, value: str) -> str:
        cleaned = " ".join(value.strip().split())
        if len(cleaned) < 3:
            raise ValueError("Injected angle must be at least 3 characters.")
        return cleaned


class VerifyClaimRequest(BaseModel):
    claim: str = Field(..., min_length=8, max_length=MAX_CLAIM_CHARS)

    @field_validator("claim")
    @classmethod
    def clean_claim(cls, value: str) -> str:
        cleaned = " ".join(value.strip().split())
        if len(cleaned) < 8:
            raise ValueError("Claim must be at least 8 characters.")
        return cleaned


class CreateSourceRequest(BaseModel):
    title: str = Field(..., min_length=3, max_length=MAX_SOURCE_TITLE_CHARS)
    domain_tag: str = Field(default="Custom Notes", min_length=2, max_length=60)
    published_date: str = Field(default="2026-12-01", pattern=r"^\d{4}-\d{2}-\d{2}$")
    content: str = Field(..., min_length=40, max_length=MAX_SOURCE_CHARS)

    @field_validator("title", "domain_tag")
    @classmethod
    def clean_meta(cls, value: str) -> str:
        return " ".join(value.strip().split())


class ImportUrlRequest(BaseModel):
    url: str = Field(..., min_length=12, max_length=500)
    title: str | None = Field(default=None, max_length=MAX_SOURCE_TITLE_CHARS)
    domain_tag: str = Field(default="Imported Web", min_length=2, max_length=60)
