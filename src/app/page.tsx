"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ArrowSquareOut, Play, Trash } from "@phosphor-icons/react";
import { FanOutTree } from "@/components/FanOutTree";
import { InjectBranchModal } from "@/components/InjectBranchModal";
import { SourceInspector } from "@/components/SourceInspector";
import { VerifiedBrief } from "@/components/VerifiedBrief";
import {
  cancelBranch,
  deleteRun,
  fetchArtifacts,
  fetchPresets,
  fetchRuns,
  injectBranch,
  streamResearchRun,
} from "@/lib/api";
import { buildCardMap } from "@/lib/export";
import type {
  ArtifactSummary,
  BranchRecord,
  PresetQuery,
  RunRecord,
} from "@/lib/types";

export default function ResearchHomePage() {
  const [presets, setPresets] = useState<PresetQuery[]>([]);
  const [runs, setRuns] = useState<RunRecord[]>([]);
  const [activeRun, setActiveRun] = useState<RunRecord | null>(null);
  const [artifacts, setArtifacts] = useState<ArtifactSummary[]>([]);

  const [question, setQuestion] = useState("");
  const [selectedPresetKey, setSelectedPresetKey] = useState<string | null>(null);
  const [includeStressClaim, setIncludeStressClaim] = useState(true);

  const [loadingInitial, setLoadingInitial] = useState(true);
  const [isStreaming, setIsStreaming] = useState(false);
  const [streamingRunId, setStreamingRunId] = useState<string | null>(null);
  const [streamStage, setStreamStage] = useState<string>("");
  const [liveBranches, setLiveBranches] = useState<BranchRecord[]>([]);

  const [selectedBranchId, setSelectedBranchId] = useState<string | null>(null);
  const [selectedClaimId, setSelectedClaimId] = useState<string | null>(null);
  const [showPruned, setShowPruned] = useState(true);
  const [confirmDeleteRunId, setConfirmDeleteRunId] = useState<string | null>(null);

  const [busyBranchId, setBusyBranchId] = useState<string | null>(null);
  const [injectOpen, setInjectOpen] = useState(false);
  const [injectSubmitting, setInjectSubmitting] = useState(false);
  const [injectError, setInjectError] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const abortRef = useRef<AbortController | null>(null);

  const loadWorkspaceData = useCallback(async () => {
    setLoadingInitial(true);
    try {
      const [presetList, runList] = await Promise.all([
        fetchPresets(),
        fetchRuns(12),
      ]);
      setPresets(presetList);
      setRuns(runList);
      if (runList.length > 0) {
        const latest = runList[0];
        setActiveRun(latest);
        if (latest.brief_claims.length > 0) {
          setSelectedClaimId(latest.brief_claims[0].id);
        }
        const artList = await fetchArtifacts(latest.run_id);
        setArtifacts(artList);
      } else if (presetList.length > 0) {
        setQuestion(presetList[0].question);
        setSelectedPresetKey(presetList[0].key);
      }
    } catch (err) {
      setErrorMsg(
        err instanceof Error
          ? err.message
          : "Could not load research workspace.",
      );
    } finally {
      setLoadingInitial(false);
    }
  }, []);

  useEffect(() => {
    loadWorkspaceData();
    return () => {
      abortRef.current?.abort();
    };
  }, [loadWorkspaceData]);

  const cardMap = useMemo(
    () => (activeRun ? buildCardMap(activeRun) : new Map()),
    [activeRun],
  );

  const selectedClaim = useMemo(() => {
    if (!activeRun || !selectedClaimId) return null;
    return activeRun.brief_claims.find((c) => c.id === selectedClaimId) ?? null;
  }, [activeRun, selectedClaimId]);

  async function selectRun(run: RunRecord) {
    setActiveRun(run);
    setSelectedBranchId(null);
    setSelectedClaimId(run.brief_claims[0]?.id ?? null);
    setErrorMsg(null);
    try {
      const artList = await fetchArtifacts(run.run_id);
      setArtifacts(artList);
    } catch {
      setArtifacts([]);
    }
  }

  async function handleRunResearch(e?: React.FormEvent) {
    if (e) e.preventDefault();
    const trimmed = question.trim();
    if (trimmed.length < 8 || isStreaming) return;

    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setErrorMsg(null);
    setIsStreaming(true);
    setStreamingRunId(null);
    setStreamStage("Planning parallel research branches...");
    setLiveBranches([]);
    setSelectedBranchId(null);
    setSelectedClaimId(null);
    setArtifacts([]);

    try {
      const completed = await streamResearchRun(
        trimmed,
        selectedPresetKey,
        includeStressClaim,
        {
          onRunCreated: (runId) => {
            setStreamingRunId(runId);
          },
          onPlanner: (_runId, branches) => {
            setStreamStage(`Fan-out across ${branches.length} parallel branches`);
            setLiveBranches(branches);
          },
          onBranchStarted: (_runId, branchId) => {
            setLiveBranches((prev) =>
              prev.map((b) => (b.id === branchId ? { ...b, status: "RUNNING" } : b)),
            );
          },
          onBranchCompleted: (_runId, branch) => {
            setLiveBranches((prev) =>
              prev.map((b) => (b.id === branch.id ? branch : b)),
            );
          },
          onBranchCancelled: (_runId, branch) => {
            setLiveBranches((prev) =>
              prev.map((b) => (b.id === branch.id ? branch : b)),
            );
          },
          onSynthesizer: (activeCount) => {
            setStreamStage(`Synthesizing distilled cards from ${activeCount} branches...`);
          },
          onVerifier: (summary) => {
            setStreamStage(
              `Verified ${summary.verified_count} claims, pruned ${summary.pruned_count}.`,
            );
          },
          onComplete: async (run) => {
            setActiveRun(run);
            setLiveBranches(run.branches);
            setSelectedClaimId(run.brief_claims[0]?.id ?? null);
            setRuns((prev) => [
              run,
              ...prev.filter((r) => r.run_id !== run.run_id),
            ]);
            try {
              const artList = await fetchArtifacts(run.run_id);
              setArtifacts(artList);
            } catch {
              setArtifacts([]);
            }
          },
          onError: (msg) => {
            setErrorMsg(msg);
          },
        },
        controller.signal,
      );
      if (!completed && !controller.signal.aborted) {
        const refreshed = await fetchRuns(12);
        setRuns(refreshed);
      }
    } catch (err) {
      if ((err as Error).name !== "AbortError") {
        setErrorMsg(
          err instanceof Error
            ? err.message
            : "Research stream failed. Please retry.",
        );
      }
    } finally {
      setIsStreaming(false);
      setStreamingRunId(null);
      setStreamStage("");
    }
  }

  async function handleCancelBranch(branchId: string) {
    const targetRunId = isStreaming ? streamingRunId : activeRun?.run_id;
    if (!targetRunId) return;
    setBusyBranchId(branchId);
    setErrorMsg(null);
    try {
      const updated = await cancelBranch(targetRunId, branchId);
      if (isStreaming) {
        setLiveBranches((prev) =>
          prev.map((b) =>
            b.id === branchId ? { ...b, status: "CANCELLED_BY_USER" } : b,
          ),
        );
      } else {
        setActiveRun(updated);
        setRuns((prev) =>
          prev.map((r) => (r.run_id === updated.run_id ? updated : r)),
        );
        if (selectedBranchId === branchId) setSelectedBranchId(null);
        if (
          selectedClaimId &&
          !updated.brief_claims.some((c) => c.id === selectedClaimId)
        ) {
          setSelectedClaimId(updated.brief_claims[0]?.id ?? null);
        }
      }
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Could not cancel branch.",
      );
    } finally {
      setBusyBranchId(null);
    }
  }

  async function handleInjectBranch(angle: string, query?: string) {
    if (!activeRun) return;
    setInjectSubmitting(true);
    setInjectError(null);
    try {
      const updated = await injectBranch(activeRun.run_id, angle, query);
      setActiveRun(updated);
      setRuns((prev) =>
        prev.map((r) => (r.run_id === updated.run_id ? updated : r)),
      );
      const artList = await fetchArtifacts(updated.run_id);
      setArtifacts(artList);
      setInjectOpen(false);
    } catch (err) {
      setInjectError(
        err instanceof Error ? err.message : "Could not inject branch.",
      );
    } finally {
      setInjectSubmitting(false);
    }
  }

  async function handleDeleteRun(runId: string) {
    try {
      await deleteRun(runId);
      setConfirmDeleteRunId(null);
      const remaining = runs.filter((r) => r.run_id !== runId);
      setRuns(remaining);
      if (activeRun?.run_id === runId) {
        if (remaining.length > 0) {
          await selectRun(remaining[0]);
        } else {
          setActiveRun(null);
          setArtifacts([]);
          setSelectedClaimId(null);
        }
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not delete run.");
    }
  }

  function applyPreset(preset: PresetQuery) {
    setQuestion(preset.question);
    setSelectedPresetKey(preset.key);
    setErrorMsg(null);
  }

  const displayedBranches = isStreaming
    ? liveBranches
    : (activeRun?.branches ?? []);

  return (
    <div className="space-y-6">
      {/* Editorial Question Composer */}
      <section className="no-print rounded-lg border border-[#E2E0D8] bg-white p-5 sm:p-6">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h1
            className="font-editorial font-medium tracking-[-0.025em] text-[#18181B]"
            style={{ fontSize: "clamp(1.6rem, 2.8vw, 2.25rem)" }}
          >
            Deep research desk
          </h1>
          {activeRun ? (
            <Link
              href={`/citations?run=${encodeURIComponent(activeRun.run_id)}`}
              className="ui-pill inline-flex items-center gap-1.5 text-xs font-medium text-[#0E7490] hover:underline"
            >
              Open citation graph
              <ArrowSquareOut size={13} aria-hidden="true" />
            </Link>
          ) : null}
        </div>

        <form onSubmit={handleRunResearch} className="mt-4 space-y-3">
          <label htmlFor="research-question-input" className="sr-only">
            Research question
          </label>
          <textarea
            id="research-question-input"
            rows={2}
            maxLength={600}
            value={question}
            onChange={(e) => {
              setQuestion(e.target.value);
              setSelectedPresetKey(null);
            }}
            placeholder="Ask a multi-part technical, security, pricing, or compliance question..."
            className="w-full rounded-md border border-[#E2E0D8] bg-[#F7F6F2] px-4 py-3 text-[15px] text-[#18181B] placeholder:text-[#66666E] focus:bg-white resize-none"
          />

          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-1.5">
              {presets.map((preset) => {
                const active = selectedPresetKey === preset.key;
                return (
                  <button
                    key={preset.key}
                    type="button"
                    onClick={() => applyPreset(preset)}
                    className={`ui-pill rounded-md border px-2.5 py-1.5 text-xs font-medium transition-colors ${
                      active
                        ? "border-[#0E7490] bg-[#ECFEFF] text-[#0E7490]"
                        : "border-[#E2E0D8] bg-[#F7F6F2] text-[#52525B] hover:border-[#C9C6BC] hover:text-[#18181B]"
                    }`}
                  >
                    {preset.title}
                  </button>
                );
              })}
            </div>

            <div className="flex flex-wrap items-center gap-3">
              <label className="flex items-center gap-1.5 text-xs text-[#52525B] whitespace-nowrap cursor-pointer">
                <input
                  type="checkbox"
                  checked={includeStressClaim}
                  onChange={(e) => setIncludeStressClaim(e.target.checked)}
                  className="accent-[#18181B]"
                />
                Test claim pruning
              </label>

              <button
                type="submit"
                disabled={isStreaming || question.trim().length < 8}
                className="ui-pill inline-flex items-center gap-1.5 rounded-md bg-[#18181B] px-4 py-2 text-sm font-medium text-white hover:bg-[#27272A] disabled:opacity-50"
              >
                <Play size={14} weight="fill" aria-hidden="true" />
                {isStreaming ? "Running..." : "Run research"}
              </button>
            </div>
          </div>
        </form>

        {isStreaming && streamStage ? (
          <p className="mt-3 font-data text-xs text-[#0E7490]" role="status">
            {streamStage}
          </p>
        ) : null}

        {errorMsg ? (
          <p
            role="alert"
            className="mt-3 rounded-md border border-[#FECDD3] bg-[#FFF1F2] px-3 py-2 text-xs text-[#BE123C]"
          >
            {errorMsg}
          </p>
        ) : null}
      </section>

      {/* Initial loading / empty state */}
      {loadingInitial && !activeRun ? (
        <div className="rounded-lg border border-[#E2E0D8] bg-white p-8 text-center">
          <p className="text-sm text-[#52525B]">Loading workspace...</p>
        </div>
      ) : displayedBranches.length === 0 && !activeRun ? (
        <div className="rounded-lg border border-[#E2E0D8] bg-white p-10 text-center space-y-2">
          <h2 className="font-editorial text-2xl font-medium text-[#18181B]">
            Start a parallel investigation
          </h2>
          <p className="mx-auto max-w-lg text-sm text-[#52525B] leading-relaxed">
            Choose a preset above or enter your own question. The planner splits
            it into isolated branches, quarantines raw source text outside the
            synthesizer, and verifies every claim against verbatim quotes.
          </p>
        </div>
      ) : null}

      {/* Parallel Fan-Out / Fan-In Tree */}
      {displayedBranches.length > 0 ? (
        <FanOutTree
          branches={displayedBranches}
          rawTokens={isStreaming ? 0 : (activeRun?.raw_tokens ?? 0)}
          handoffTokens={isStreaming ? 0 : (activeRun?.handoff_tokens ?? 0)}
          quarantineRatio={isStreaming ? 0 : (activeRun?.quarantine_ratio ?? 0)}
          isStreaming={isStreaming}
          selectedBranchId={selectedBranchId}
          busyBranchId={busyBranchId}
          onSelectBranch={(id) => {
            setSelectedBranchId(id);
            setSelectedClaimId(null);
          }}
          onCancelBranch={handleCancelBranch}
          onOpenInject={() => {
            setInjectError(null);
            setInjectOpen(true);
          }}
        />
      ) : null}

      {/* Split Editorial Brief <-> Source Reader */}
      {activeRun && !isStreaming ? (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
          <div className="lg:col-span-7 min-w-0">
            <VerifiedBrief
              question={activeRun.question}
              claims={activeRun.brief_claims}
              cardMap={cardMap}
              selectedClaimId={selectedClaimId}
              selectedBranchId={selectedBranchId}
              showPruned={showPruned}
              onTogglePruned={() => setShowPruned((prev) => !prev)}
              onSelectClaim={(cid) => setSelectedClaimId(cid)}
            />
          </div>
          <div className="lg:col-span-5 min-w-0 lg:sticky lg:top-20">
            <SourceInspector
              runId={activeRun.run_id}
              selectedClaim={selectedClaim}
              branches={activeRun.branches}
              cardMap={cardMap}
              artifacts={artifacts}
              selectedBranchId={selectedBranchId}
            />
          </div>
        </div>
      ) : null}

      {/* Recent Runs Strip */}
      {runs.length > 1 ? (
        <section className="no-print rounded-lg border border-[#E2E0D8] bg-white p-4 sm:p-5">
          <h2 className="font-editorial text-lg font-medium text-[#18181B]">
            Recent runs
          </h2>
          <div className="mt-3 divide-y divide-[#E2E0D8]/70">
            {runs.slice(0, 6).map((run) => {
              const isCurrent = activeRun?.run_id === run.run_id;
              return (
                <div
                  key={run.run_id}
                  className="py-2.5 flex items-center justify-between gap-3"
                >
                  <button
                    type="button"
                    onClick={() => selectRun(run)}
                    className={`min-w-0 flex-1 text-left text-sm truncate hover:text-[#0E7490] ${
                      isCurrent ? "font-medium text-[#18181B]" : "text-[#52525B]"
                    }`}
                  >
                    {run.question}
                  </button>
                  <div className="flex items-center gap-2 shrink-0">
                    <span className="hidden sm:inline font-data text-[11px] text-[#166534]">
                      -{Math.round(run.quarantine_ratio * 100)}%
                    </span>
                    <span className="font-data text-[11px] text-[#52525B]">
                      {run.branches.length} br
                    </span>
                    {confirmDeleteRunId === run.run_id ? (
                      <div className="flex items-center gap-1">
                        <button
                          type="button"
                          onClick={() => handleDeleteRun(run.run_id)}
                          className="ui-pill rounded border border-[#FECDD3] bg-[#FFF1F2] px-2 py-0.5 text-[11px] font-medium text-[#BE123C] hover:bg-[#FFE4E6]"
                        >
                          Confirm
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmDeleteRunId(null)}
                          className="ui-pill rounded border border-[#E2E0D8] bg-white px-2 py-0.5 text-[11px] text-[#52525B] hover:bg-[#F1EFE9]"
                        >
                          Cancel
                        </button>
                      </div>
                    ) : (
                      <button
                        type="button"
                        onClick={() => setConfirmDeleteRunId(run.run_id)}
                        aria-label={`Delete run ${run.run_id}`}
                        className="rounded p-1 text-[#66666E] hover:bg-[#FFF1F2] hover:text-[#BE123C]"
                      >
                        <Trash size={14} aria-hidden="true" />
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </section>
      ) : null}

      <InjectBranchModal
        open={injectOpen}
        remainingSlots={Math.max(0, 6 - (activeRun?.branches.length ?? 0))}
        submitting={injectSubmitting}
        error={injectError}
        onClose={() => setInjectOpen(false)}
        onSubmit={handleInjectBranch}
      />
    </div>
  );
}
