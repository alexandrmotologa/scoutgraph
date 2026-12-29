"use client";

import { Plus, Prohibit, ArrowCounterClockwise } from "@phosphor-icons/react";
import type { BranchRecord, BranchStatus } from "@/lib/types";

interface Props {
  branches: BranchRecord[];
  maxBranches?: number;
  rawTokens: number;
  handoffTokens: number;
  quarantineRatio: number;
  isStreaming: boolean;
  selectedBranchId: string | null;
  busyBranchId: string | null;
  onSelectBranch: (branchId: string | null) => void;
  onCancelBranch: (branchId: string) => void;
  onOpenInject: () => void;
}

const STATUS_META: Record<
  BranchStatus,
  { label: string; cls: string }
> = {
  QUEUED: {
    label: "Queued",
    cls: "bg-[#F1EFE9] text-[#52525B] border-[#E2E0D8]",
  },
  RUNNING: {
    label: "Running",
    cls: "bg-[#ECFEFF] text-[#0E7490] border-[#A5F3FC]",
  },
  COMPLETED: {
    label: "Completed",
    cls: "bg-[#ECFDF5] text-[#166534] border-[#BBF7D0]",
  },
  NO_EVIDENCE: {
    label: "No evidence",
    cls: "bg-[#FFFBEB] text-[#B45309] border-[#FDE68A]",
  },
  FAILED: {
    label: "Failed",
    cls: "bg-[#FFF1F2] text-[#BE123C] border-[#FECDD3]",
  },
  CANCELLED_BY_USER: {
    label: "Cancelled",
    cls: "bg-[#F1EFE9] text-[#52525B] border-[#E2E0D8]",
  },
};

export function FanOutTree({
  branches,
  maxBranches = 6,
  rawTokens,
  handoffTokens,
  quarantineRatio,
  isStreaming,
  selectedBranchId,
  busyBranchId,
  onSelectBranch,
  onCancelBranch,
  onOpenInject,
}: Props) {
  const activeCount = branches.filter((b) => b.status !== "CANCELLED_BY_USER").length;
  const savingsPct = Math.round(quarantineRatio * 100);
  const canInject = branches.length < maxBranches && !isStreaming;

  return (
    <section
      aria-label="Parallel research branches"
      className="rounded-lg border border-[#E2E0D8] bg-white p-4 sm:p-5"
    >
      <div className="flex flex-wrap items-center justify-between gap-3 pb-4 border-b border-[#E2E0D8]">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 min-w-0">
          <h2 className="font-editorial text-xl font-medium tracking-[-0.015em] text-[#18181B]">
            Parallel branches
          </h2>
          <span className="ui-pill font-data text-xs px-2 py-0.5 rounded border border-[#A5F3FC] bg-[#ECFEFF] text-[#0E7490]">
            {activeCount} active / {branches.length} total
          </span>
          {rawTokens > 0 ? (
            <span className="ui-pill font-data text-xs px-2 py-0.5 rounded border border-[#BBF7D0] bg-[#ECFDF5] text-[#166534]">
              -{savingsPct}% context
              <span className="hidden sm:inline">
                {" "}({rawTokens.toLocaleString()} raw to {handoffTokens.toLocaleString()} handoff)
              </span>
            </span>
          ) : null}
        </div>

        <div className="flex items-center gap-2 shrink-0">
          {selectedBranchId ? (
            <button
              type="button"
              onClick={() => onSelectBranch(null)}
              className="ui-pill inline-flex items-center gap-1.5 rounded-md border border-[#E2E0D8] bg-[#F7F6F2] px-2.5 py-1.5 text-xs font-medium text-[#52525B] hover:text-[#18181B]"
            >
              <ArrowCounterClockwise size={14} aria-hidden="true" />
              All branches
            </button>
          ) : null}
          <button
            type="button"
            onClick={onOpenInject}
            disabled={!canInject}
            className="ui-pill inline-flex items-center gap-1.5 rounded-md border border-[#18181B] bg-[#18181B] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#27272A] disabled:opacity-45 disabled:cursor-not-allowed"
          >
            <Plus size={14} weight="bold" aria-hidden="true" />
            Inject angle
          </button>
        </div>
      </div>

      {/* Fan-out hairline connector */}
      <div className="hidden md:flex items-center gap-3 pt-3 pb-2 text-xs text-[#52525B]">
        <span className="ui-pill font-data text-[11px] text-[#52525B]">
          planner
        </span>
        <span className="h-px flex-1 bg-[#E2E0D8]" aria-hidden="true" />
        <span className="ui-pill font-data text-[11px] text-[#0E7490]">
          Send() fan-out
        </span>
        <span className="h-px flex-1 bg-[#E2E0D8]" aria-hidden="true" />
        <span className="ui-pill font-data text-[11px] text-[#52525B]">
          artifact quarantine
        </span>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3 mt-3 md:mt-1">
        {branches.map((branch) => {
          const meta = STATUS_META[branch.status] ?? STATUS_META.QUEUED;
          const isCancelled = branch.status === "CANCELLED_BY_USER";
          const isSelected = selectedBranchId === branch.id;
          const isBusy = busyBranchId === branch.id;
          const branchPct = Math.round(branch.quarantine_ratio * 100);
          const canCancel =
            !isCancelled &&
            (branch.status === "COMPLETED" ||
              branch.status === "NO_EVIDENCE" ||
              branch.status === "RUNNING" ||
              branch.status === "QUEUED");

          return (
            <div
              key={branch.id}
              className={`rounded-md border p-3.5 transition-colors flex flex-col justify-between gap-2.5 ${
                branch.status === "RUNNING" ? "branch-running" : ""
              } ${
                isSelected
                  ? "border-[#0E7490] bg-[#ECFEFF]/35"
                  : isCancelled
                    ? "border-[#E2E0D8] bg-[#F7F6F2] opacity-70"
                    : "border-[#E2E0D8] bg-[#F7F6F2]/55 hover:border-[#C9C6BC]"
              }`}
            >
              <div className="space-y-2">
                <div className="flex items-start justify-between gap-2">
                  <button
                    type="button"
                    onClick={() =>
                      onSelectBranch(isSelected ? null : branch.id)
                    }
                    className={`text-left text-sm font-medium leading-snug hover:text-[#0E7490] transition-colors ${
                      isCancelled
                        ? "line-through text-[#52525B]"
                        : "text-[#18181B]"
                    }`}
                  >
                    {branch.angle}
                  </button>
                  <span
                    className={`ui-pill font-data text-[10px] px-2 py-0.5 rounded border ${meta.cls}`}
                  >
                    {meta.label}
                  </span>
                </div>

                {branch.is_injected ? (
                  <span className="ui-pill inline-block font-data text-[10px] px-1.5 py-0.5 rounded border border-[#A5F3FC] bg-white text-[#0E7490]">
                    injected
                  </span>
                ) : null}

                {branch.error_message ? (
                  <p className="text-xs text-[#52525B] leading-relaxed">
                    {branch.error_message}
                  </p>
                ) : null}
              </div>

              <div className="flex items-center justify-between gap-2 pt-2 border-t border-[#E2E0D8]/80">
                <div className="font-data text-[11px] text-[#52525B] truncate">
                  {branch.raw_tokens > 0 ? (
                    <>
                      <span>
                        {branch.raw_tokens}
                        {"->"}
                        {branch.handoff_tokens} tok
                      </span>
                      {branch.handoff_tokens > branch.raw_tokens ? (
                        <span className="ml-1.5 text-[#B45309]">
                          +{branch.handoff_tokens - branch.raw_tokens} overhead
                        </span>
                      ) : (
                        <span className="ml-1.5 text-[#166534]">
                          -{branchPct}%
                        </span>
                      )}
                    </>
                  ) : (
                    <span>{branch.latency_ms}ms</span>
                  )}
                </div>

                {canCancel ? (
                  <button
                    type="button"
                    disabled={isBusy}
                    onClick={() => onCancelBranch(branch.id)}
                    className="ui-pill inline-flex items-center gap-1 rounded border border-[#E2E0D8] bg-white px-2 py-1 text-[11px] font-medium text-[#52525B] hover:border-[#FECDD3] hover:bg-[#FFF1F2] hover:text-[#BE123C] disabled:opacity-50"
                    aria-label={`Cancel branch ${branch.angle}`}
                  >
                    <Prohibit size={12} aria-hidden="true" />
                    {isBusy ? "Updating..." : "Cancel"}
                  </button>
                ) : null}
              </div>
            </div>
          );
        })}
      </div>

      {/* Fan-in bar */}
      <div className="hidden md:flex items-center gap-3 pt-3 text-xs text-[#52525B]">
        <span className="ui-pill font-data text-[11px] text-[#52525B]">
          distilled evidence cards
        </span>
        <span className="h-px flex-1 bg-[#E2E0D8]" aria-hidden="true" />
        <span className="ui-pill font-data text-[11px] text-[#166534]">
          synthesizer + claim verifier
        </span>
      </div>
    </section>
  );
}
