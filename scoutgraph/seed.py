"""Seeded executive presets and multi-domain technical/business research dossiers."""

from __future__ import annotations

from scoutgraph.models import PresetQuery

PRESET_QUERIES: list[PresetQuery] = [
    PresetQuery(
        key="pinecone-pgvector-eu",
        title="Pinecone vs pgvector EU Migration",
        domain="Infrastructure & Compliance",
        question=(
            "Evaluate migrating our EU SaaS knowledge base from Pinecone to PostgreSQL "
            "pgvector across cost, GDPR, latency, and ops risk."
        ),
        suggested_angles=[
            "Cost and pricing comparison",
            "GDPR and EU data residency",
            "Query latency and HNSW throughput",
            "Operations and migration risk",
        ],
    ),
    PresetQuery(
        key="build-buy-ai-support",
        title="Build vs Buy AI Support Agent",
        domain="Product Strategy",
        question=(
            "Compare building an in-house AI support agent versus buying a SaaS platform "
            "across total cost, accuracy, integration effort, and vendor lock-in."
        ),
        suggested_angles=[
            "Total cost of ownership",
            "Accuracy and hallucination risk",
            "Integration and engineering effort",
            "Vendor lock-in and exit portability",
        ],
    ),
    PresetQuery(
        key="soc2-gdpr-rag",
        title="SOC 2 & GDPR Readiness for RAG SaaS",
        domain="Security & Governance",
        question=(
            "Assess SOC 2 Type II and GDPR readiness for a multi-tenant RAG SaaS covering "
            "encryption, tenant isolation, audit logging, and data retention."
        ),
        suggested_angles=[
            "Encryption and key management",
            "Tenant isolation and RLS enforcement",
            "Audit logging and evidence retention",
            "GDPR deletion and DSAR compliance",
        ],
    ),
]


SEED_SOURCES: list[dict[str, str]] = [
    {
        "source_code": "FIN-PGV-01",
        "title": "Vector Store TCO Benchmark: Pinecone vs RDS pgvector (EU-Central)",
        "domain_tag": "Cost & Pricing",
        "published_date": "2026-10-14",
        "content": (
            "Across an EU SaaS workload of 4.2 million 384-dimensional embeddings and 180 queries per second peak, "
            "Pinecone Standard pods in eu-west1-gcp billed $1,420/mo including replica failover and storage overages. "
            "Consolidating those same vectors into an existing PostgreSQL 16 instance upgraded from db.r6g.large to "
            "db.r6g.xlarge in Frankfurt eu-central-1 increased database spend by $385/mo, yielding a 72.9% monthly "
            "infrastructure savings.\n\n"
            "Storage overhead for HNSW indexes with m=16 and ef_construction=64 consumed 11.4 GB of memory and disk "
            "for 4.2 million rows with 384-dim float32 vectors, plus 2.8 GB for the tsvector GIN lexical index. "
            "Teams that already operate standby read replicas avoid paying a second vendor's minimum pod commitment "
            "during off-peak nights.\n\n"
            "Break-even analysis shows PostgreSQL pgvector remains cheaper until workloads exceed 25 million vectors "
            "or require dedicated cross-region active-active writes. Above 25 million vectors, memory sizing for "
            "HNSW graphs pushes managed Postgres upgrades past $2,100/mo, narrowing the cost advantage over managed "
            "serverless vector indexes."
        ),
    },
    {
        "source_code": "LEG-GDPR-02",
        "title": "EU Data Residency & Subprocessor Assessment for Vector Search",
        "domain_tag": "GDPR & Privacy",
        "published_date": "2026-09-28",
        "content": (
            "Under GDPR Article 28 and Chapter V, storing customer embeddings in a third-party vector SaaS introduces "
            "an additional subprocessor requiring signed Standard Contractual Clauses (SCCs), a Data Processing Addendum, "
            "and a documented transfer impact assessment whenever telemetry or control-plane logs touch US regions. "
            "Pinecone's regional hosting keeps raw vectors in Ireland, yet billing metadata and support diagnostics "
            "require explicit subprocessor disclosure in customer trust packets.\n\n"
            "Moving embeddings into the existing Frankfurt eu-central-1 PostgreSQL database eliminates one external "
            "subprocessor and aligns vector deletion with relational CASCADE foreign keys. When a tenant invokes "
            "Article 17 right to erasure, deleting the parent document row removes its chunks, tsvector entries, and "
            "vector embeddings inside one ACID transaction within 24 hours instead of reconciling asynchronous API deletes.\n\n"
            "For regulated enterprise buyers in DACH and Nordic markets, reducing subprocessor count shortened security "
            "questionnaire review cycles by 14 days on average during Q3 2026 procurements. Auditors noted that "
            "PostgreSQL Row-Level Security policies ensure tenant predicates cannot be omitted by application queries."
        ),
    },
    {
        "source_code": "PERF-HNSW-03",
        "title": "pgvector 0.8 HNSW Latency & Recall Load Test Report",
        "domain_tag": "Performance & Latency",
        "published_date": "2026-11-05",
        "content": (
            "Load tests on PostgreSQL 16 with pgvector 0.8 measured p95 query latency at 42ms for hybrid RRF search "
            "(combining HNSW cosine distance with tsvector GIN ranking) at 180 QPS on 4.2 million 384-dim chunks. "
            "Pinecone achieved 18ms p95 dense-only latency at identical concurrency, making managed pods 24ms faster "
            "at the tail for pure vector similarity lookups.\n\n"
            "Recall@10 reached 99.4% on Pinecone pods and 98.1% on pgvector HNSW when ef_search was tuned to 80. "
            "Increasing ef_search to 120 raised pgvector recall@10 to 99.1% while moving p95 latency to 57ms. "
            "For interactive research briefs and RAG pipelines whose LLM generation step averages 1,400ms, the 24ms "
            "retrieval difference accounts for less than 2% of end-to-end user-perceived response time.\n\n"
            "Iterative index scans introduced in pgvector 0.8 resolved prior post-filter under-recall issues on "
            "tenant-scoped queries. On tenants holding fewer than 1% of total rows, selective pre-filtering paired with "
            "a composite workspace_id index avoided empty top-k results."
        ),
    },
    {
        "source_code": "OPS-MIG-04",
        "title": "Operational Risk & Dual-Write Cutover Playbook for pgvector",
        "domain_tag": "Operations & Risk",
        "published_date": "2026-10-30",
        "content": (
            "Migrating from Pinecone to pgvector carries three primary operational risks: HNSW index build memory spikes, "
            "VACUUM bloat after bulk deletions, and vacuum freeze overhead on high-churn knowledge bases. During "
            "rehearsal, building the HNSW index across 4.2 million vectors required maintenance_work_mem of 8 GB and "
            "finished in 26 minutes without locking reads when built with CREATE INDEX CONCURRENTLY.\n\n"
            "Recommended cutover uses a 14-day dual-write shadow period: new document uploads write to both Pinecone "
            "and PostgreSQL while a background worker compares top-10 document overlap nightly. Teams rollback cleanly "
            "by flipping a feature flag back to Pinecone if p95 latency crosses 120ms or recall overlap falls below 92%.\n\n"
            "On-call complexity drops after decommissioning the second datastore because backup snapshots, point-in-time "
            "recovery (PITR), and Terraform state share one PostgreSQL cluster. However, heavy batch embedding backfills "
            "must run throttled to protect OLTP connection pools from CPU starvation."
        ),
    },
    {
        "source_code": "FIN-SUP-05",
        "title": "Support Automation Build vs Buy Financial Model (FY 2026)",
        "domain_tag": "Cost & Pricing",
        "published_date": "2026-11-11",
        "content": (
            "For a mid-market SaaS handling 18,000 support tickets per month, buying a turnkey AI support SaaS platform "
            "averages $4,800/mo plus $0.45 per resolved automated conversation, totaling roughly $8,850/mo at 50% deflection. "
            "Building an in-house LangGraph support agent costs $2,100/mo in LLM API and Postgres hosting once deployed, "
            "after an upfront engineering build investment of 14 engineer-weeks ($42,000 loaded cost).\n\n"
            "Simple 12-month total cost of ownership favors buying when engineering headcount is constrained: the in-house "
            "build reaches break-even at month 7 of production operation, assuming ongoing maintenance requires 0.35 FTE. "
            "Over 24 months, the internal agent saves approximately $96,000 while retaining full control over prompts, "
            "evaluation harnesses, and internal policy retrieval.\n\n"
            "Hidden costs for SaaS platforms include seat creep for QA reviewers, premium SSO add-ons priced at $900/mo, "
            "and custom connector fees for proprietary billing APIs."
        ),
    },
    {
        "source_code": "EVAL-SUP-06",
        "title": "Support Agent Accuracy, Deflection & Escalation Study",
        "domain_tag": "Quality & Accuracy",
        "published_date": "2026-10-22",
        "content": (
            "A 90-day evaluation comparing an out-of-the-box SaaS support bot against a custom grounded RAG agent found "
            "similar initial deflection on FAQ tickets (54% vs 51%), but sharp divergence on refund and billing exceptions. "
            "The custom agent achieved 94.2% citation accuracy on policy-bound replies using deterministic numeric checks, "
            "compared to 81.6% accuracy on the black-box SaaS bot where hallucinated grace periods caused 3.4% refund leakage.\n\n"
            "Human escalation handoff quality also differed substantially. In-house agents passed structured JSON summaries "
            "and exact policy chunk quotes to Zendesk/Linear, lowering average agent handle time from 9.2 minutes to "
            "4.8 minutes. Vendors restrict direct access to retrieval logs, complicating root-cause audits after bad answers.\n\n"
            "Teams launching in under 30 days typically accept vendor guardrails on tier-1 FAQs while routing high-liability "
            "billing, cancellation, and compliance questions strictly to human queues or verified internal workflows."
        ),
    },
    {
        "source_code": "ENG-INT-07",
        "title": "Integration Effort & Maintenance Burden for AI Support Systems",
        "domain_tag": "Operations & Effort",
        "published_date": "2026-09-19",
        "content": (
            "Integrating a turnkey SaaS AI support platform with Intercom or Zendesk took 10 business days to reach pilot, "
            "primarily mapping webhook secrets, help-center sync schedules, and role permissions. Deep transactional actions "
            "such as prorated invoice adjustments or account restoration still required writing custom REST middleware "
            "taking another 4 engineer-weeks.\n\n"
            "In contrast, an internal Python FastAPI and LangGraph agent required 6 weeks to reach shadow mode and 8 weeks "
            "for controlled rollout with approval gates. Maintenance overhead averages 14 hours per month to update policy "
            "embeddings, inspect flagged traces, and run regression tests after model upgrades.\n\n"
            "Organizations with fewer than 4 backend engineers generally benefit from buying first and scheduling an "
            "evaluation of an internal replacement only after ticket volume exceeds 25,000 per month."
        ),
    },
    {
        "source_code": "LOCK-SUP-08",
        "title": "Vendor Lock-In & Portability Risk Matrix for SaaS AI Tools",
        "domain_tag": "Vendor Lock-In",
        "published_date": "2026-11-02",
        "content": (
            "SaaS AI support vendors frequently keep evaluation datasets, fine-tuned routing weights, and conversation "
            "labeling taxonomies inside proprietary formats. Exiting a contract requires exporting raw transcripts via "
            "rate-limited APIs and rebuilding ticket intent classifiers from scratch, creating an estimated 6 to 9 week "
            "switching cost.\n\n"
            "In-house architectures using open standards such as LangGraph, OpenTelemetry traces, and PostgreSQL store "
            "prompts, embeddings, and human feedback inside customer-owned repositories. Swapping foundation model providers "
            "requires changing one adapter configuration rather than renegotiating a multi-year SaaS agreement.\n\n"
            "Contract mitigations recommended by procurement include annual termination rights without auto-renewal "
            "penalties, full JSON export SLAs within 15 business days, and contractual bans on training shared vendor "
            "models on customer ticket transcripts."
        ),
    },
    {
        "source_code": "SEC-ENC-09",
        "title": "SOC 2 Type II Encryption & Key Management Controls for RAG",
        "domain_tag": "Security & Encryption",
        "published_date": "2026-10-08",
        "content": (
            "SOC 2 CC6.1 and CC6.7 readiness for a multi-tenant RAG SaaS mandates TLS 1.3 in transit and AES-256 encryption "
            "at rest across relational tables, vector storage, object buckets, and automated backups. Enterprise tier buyers "
            "increasingly request envelope encryption via KMS with 90-day automated rotation schedules and immutable key "
            "usage trails.\n\n"
            "API keys for upstream LLM providers must never reside in client bundles or commit histories; secret managers "
            "should inject credentials into backend runtime environments only. Prompt injection defenses should strip "
            "untrusted HTML tags and treat retrieved chunks strictly as quoted data rather than executable instructions.\n\n"
            "Penetration tests conducted during 2026 found that unencrypted temporary embedding exports in CI artifacts "
            "and overly permissive CORS wildcards accounted for 38% of initial SOC 2 readiness remediation tickets."
        ),
    },
    {
        "source_code": "SEC-RLS-10",
        "title": "Multi-Tenant Isolation & PostgreSQL RLS Verification Guide",
        "domain_tag": "Tenant Isolation",
        "published_date": "2026-11-18",
        "content": (
            "Cross-tenant data leakage is the highest-severity risk in shared RAG vector indexes. Enforcing fail-closed "
            "PostgreSQL Row-Level Security (RLS) on every document, chunk, run, and artifact table guarantees that missing "
            "or malformed tenant headers return 0 rows instead of exposing neighboring workspaces.\n\n"
            "Security audits require avoiding SECURITY DEFINER functions in exposed public schemas because they execute "
            "with owner privileges and bypass RLS checks by default. Every database RPC function should declare "
            "SECURITY INVOKER, pin search_path explicitly, and validate the active tenant context before reading vectors.\n\n"
            "Automated CI isolation tests should seed two distinct tenants and assert that vector similarity queries, "
            "lexical search, and artifact inspection endpoints return zero cross-tenant hits across 100% of API routes."
        ),
    },
    {
        "source_code": "SEC-AUD-11",
        "title": "Audit Logging, Evidence Collection & Retention Policy (SOC 2)",
        "domain_tag": "Audit & Retention",
        "published_date": "2026-10-25",
        "content": (
            "SOC 2 Type II auditors typically inspect a 6-month continuous observation window covering access reviews, "
            "production deploy approvals, secret rotations, and security event logs. Structured JSON logs must record "
            "timestamps, actor workspace IDs, action names, status codes, and latency metrics while redacting PII, "
            "authorization headers, and raw uploaded documents.\n\n"
            "Retention schedules must balance compliance evidence with GDPR data minimization. Security audit metadata "
            "is retained for 365 days in append-only storage, whereas temporary raw prompt payloads and uploaded research "
            "artifacts expire automatically after 30 days unless explicitly pinned by the workspace owner.\n\n"
            "Rate limiting via atomic fixed-window counters (for example 60 requests per 60 seconds per workspace bucket) "
            "mitigates denial-of-wallet abuse on expensive LLM synthesis endpoints while producing verifiable audit counts."
        ),
    },
    {
        "source_code": "SEC-DSAR-12",
        "title": "GDPR Article 17 Erasure & DSAR Workflows for Embedded Documents",
        "domain_tag": "GDPR & Privacy",
        "published_date": "2026-11-22",
        "content": (
            "Fulfilling a GDPR Data Subject Access Request (DSAR) or deletion order within the statutory 30-day deadline "
            "requires tracking lineage from every source document down to its derived chunks, vector embeddings, cached "
            "responses, and offloaded research artifacts. Relational foreign keys with ON DELETE CASCADE ensure that "
            "removing a source document clears all associated vector chunks immediately.\n\n"
            "Export endpoints should provide structured Markdown, CSV, and JSON bundles of citations and metadata so "
            "compliance teams satisfy Article 20 portability requests without manual SQL queries. Backup restoration "
            "playbooks must replay a tombstone deletion log before re-exposing restored databases so erased records do not "
            "reappear.\n\n"
            "Zero-data-retention (ZDR) agreements with upstream LLM API vendors prevent prompt payloads from entering "
            "vendor training corpora or 30-day abuse monitoring logs when processing EU personal data."
        ),
    },
]
