import type {
  ArtifactSummary,
  BranchRecord,
  BriefClaim,
  CitationEdge,
  HealthInfo,
  PresetQuery,
  RunRecord,
  SourceRecord,
} from "./types";

const WORKSPACE_STORAGE_KEY = "scoutgraph_workspace_id";

export function getWorkspaceId(): string {
  if (typeof window === "undefined") return "default-desk";
  const existing = window.localStorage.getItem(WORKSPACE_STORAGE_KEY);
  if (existing && /^[a-z0-9][a-z0-9_-]{3,63}$/.test(existing)) {
    return existing;
  }
  const randomSuffix = Math.random().toString(36).slice(2, 10);
  const generated = `desk-${randomSuffix}`;
  window.localStorage.setItem(WORKSPACE_STORAGE_KEY, generated);
  return generated;
}

function apiHeaders(extra?: Record<string, string>): Record<string, string> {
  return {
    "Content-Type": "application/json",
    "X-Scoutgraph-Workspace-Id": getWorkspaceId(),
    ...extra,
  };
}

async function parseError(resp: Response): Promise<string> {
  try {
    const data = await resp.json();
    if (typeof data?.detail === "string") return data.detail;
  } catch {
    // Ignore non-JSON error body
  }
  return `Request failed (${resp.status}). Please retry.`;
}

export async function fetchHealth(): Promise<HealthInfo> {
  const resp = await fetch("/api/health", { cache: "no-store" });
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function fetchPresets(): Promise<PresetQuery[]> {
  const resp = await fetch("/api/presets", { cache: "no-store" });
  if (!resp.ok) throw new Error(await parseError(resp));
  const data = await resp.json();
  return data.presets ?? [];
}

export async function fetchRuns(limit = 20): Promise<RunRecord[]> {
  const resp = await fetch(`/api/runs?limit=${limit}`, {
    headers: apiHeaders(),
    cache: "no-store",
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  const data = await resp.json();
  return data.runs ?? [];
}

export async function fetchRun(runId: string): Promise<RunRecord> {
  const resp = await fetch(`/api/runs/${encodeURIComponent(runId)}`, {
    headers: apiHeaders(),
    cache: "no-store",
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  const data = await resp.json();
  return data.run;
}

export async function fetchArtifacts(runId: string): Promise<ArtifactSummary[]> {
  const resp = await fetch(`/api/runs/${encodeURIComponent(runId)}/artifacts`, {
    headers: apiHeaders(),
    cache: "no-store",
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  const data = await resp.json();
  return data.artifacts ?? [];
}

export async function createRunSync(
  question: string,
  presetKey?: string | null,
  includeDraftStressClaim = true,
): Promise<RunRecord> {
  const resp = await fetch("/api/runs", {
    method: "POST",
    headers: apiHeaders(),
    body: JSON.stringify({
      question,
      preset_key: presetKey ?? null,
      include_draft_stress_claim: includeDraftStressClaim,
    }),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  const data = await resp.json();
  return data.run;
}

export interface StreamHandlers {
  onRunCreated?: (runId: string, question: string) => void;
  onPlanner?: (runId: string, branches: BranchRecord[]) => void;
  onBranchStarted?: (runId: string, branchId: string) => void;
  onBranchCompleted?: (runId: string, branch: BranchRecord) => void;
  onBranchCancelled?: (runId: string, branch: BranchRecord) => void;
  onSynthesizer?: (activeBranches: number) => void;
  onVerifier?: (summary: {
    verified_count: number;
    partial_count: number;
    pruned_count: number;
    quarantine_ratio: number;
  }) => void;
  onComplete?: (run: RunRecord) => void;
  onError?: (message: string) => void;
}

export async function streamResearchRun(
  question: string,
  presetKey: string | null,
  includeDraftStressClaim: boolean,
  handlers: StreamHandlers,
  signal?: AbortSignal,
): Promise<RunRecord | null> {
  const resp = await fetch("/api/runs/stream", {
    method: "POST",
    headers: apiHeaders({ Accept: "text/event-stream" }),
    body: JSON.stringify({
      question,
      preset_key: presetKey,
      include_draft_stress_claim: includeDraftStressClaim,
    }),
    signal,
  });
  if (!resp.ok || !resp.body) {
    throw new Error(await parseError(resp));
  }

  const reader = resp.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let completedRun: RunRecord | null = null;

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const blocks = buffer.split("\n\n");
    buffer = blocks.pop() ?? "";

    for (const block of blocks) {
      if (!block.trim() || block.startsWith(":")) continue;
      let eventName = "message";
      let dataRaw = "";
      for (const line of block.split("\n")) {
        if (line.startsWith("event:")) eventName = line.slice(6).trim();
        else if (line.startsWith("data:")) dataRaw += line.slice(5).trim();
      }
      if (!dataRaw) continue;
      const payload = JSON.parse(dataRaw);
      switch (eventName) {
        case "run_created":
          handlers.onRunCreated?.(payload.run_id, payload.question);
          break;
        case "planner":
          handlers.onPlanner?.(payload.run_id, payload.branches ?? []);
          break;
        case "branch_started":
          handlers.onBranchStarted?.(payload.run_id, payload.branch_id);
          break;
        case "branch_completed":
          if (payload.branch) handlers.onBranchCompleted?.(payload.run_id, payload.branch);
          break;
        case "branch_cancelled":
          if (payload.branch) handlers.onBranchCancelled?.(payload.run_id, payload.branch);
          break;
        case "synthesizer":
          handlers.onSynthesizer?.(payload.active_branches ?? 0);
          break;
        case "verifier":
          handlers.onVerifier?.(payload);
          break;
        case "complete":
          if (payload.run) {
            completedRun = payload.run as RunRecord;
            handlers.onComplete?.(completedRun);
          }
          break;
        case "error":
          handlers.onError?.(payload.detail ?? "Research execution failed.");
          break;
      }
    }
  }
  return completedRun;
}

export async function cancelBranch(runId: string, branchId: string): Promise<RunRecord> {
  const resp = await fetch(
    `/api/runs/${encodeURIComponent(runId)}/branches/${encodeURIComponent(branchId)}/cancel`,
    { method: "POST", headers: apiHeaders() },
  );
  if (!resp.ok) throw new Error(await parseError(resp));
  const data = await resp.json();
  return data.run;
}

export async function injectBranch(
  runId: string,
  angle: string,
  query?: string,
): Promise<RunRecord> {
  const resp = await fetch(`/api/runs/${encodeURIComponent(runId)}/branches/inject`, {
    method: "POST",
    headers: apiHeaders(),
    body: JSON.stringify({ angle, query: query?.trim() || null }),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  const data = await resp.json();
  return data.run;
}

export async function verifyCustomClaim(
  runId: string,
  claim: string,
): Promise<{ claim: BriefClaim; edges: CitationEdge[] }> {
  const resp = await fetch(`/api/runs/${encodeURIComponent(runId)}/verify-claim`, {
    method: "POST",
    headers: apiHeaders(),
    body: JSON.stringify({ claim }),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function deleteRun(runId: string): Promise<void> {
  const resp = await fetch(`/api/runs/${encodeURIComponent(runId)}`, {
    method: "DELETE",
    headers: apiHeaders(),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
}

export async function fetchSources(limit = 100): Promise<SourceRecord[]> {
  const resp = await fetch(`/api/sources?limit=${limit}`, {
    headers: apiHeaders(),
    cache: "no-store",
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  const data = await resp.json();
  return data.sources ?? [];
}

export async function createSource(input: {
  title: string;
  domain_tag: string;
  published_date: string;
  content: string;
}): Promise<SourceRecord> {
  const resp = await fetch("/api/sources", {
    method: "POST",
    headers: apiHeaders(),
    body: JSON.stringify(input),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  const data = await resp.json();
  return data.source;
}

export async function importSourceUrl(input: {
  url: string;
  title?: string;
  domain_tag: string;
}): Promise<SourceRecord> {
  const resp = await fetch("/api/sources/import-url", {
    method: "POST",
    headers: apiHeaders(),
    body: JSON.stringify(input),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  const data = await resp.json();
  return data.source;
}

export async function deleteSource(sourceId: string): Promise<void> {
  const resp = await fetch(`/api/sources/${encodeURIComponent(sourceId)}`, {
    method: "DELETE",
    headers: apiHeaders(),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
}
