"use client";

import { CheckCircle, Eye, EyeSlash, Warning, XCircle } from "@phosphor-icons/react";
import type { BriefClaim, ClaimStatus, EvidenceCard } from "@/lib/types";

interface Props {
  question: string;
  claims: BriefClaim[];
  cardMap: Map<string, EvidenceCard>;
  selectedClaimId: string | null;
  selectedBranchId: string | null;
  showPruned: boolean;
  onTogglePruned: () => void;
  onSelectClaim: (claimId: string) => void;
}

const STATUS_BADGE: Record<ClaimStatus, { label: string; cls: string }> = {
  VERIFIED: {
    label: "Verified",
    cls: "bg-[#ECFDF5] text-[#166534] border-[#BBF7D0]",
  },
  PARTIAL: {
    label: "Partial",
    cls: "bg-[#FFFBEB] text-[#B45309] border-[#FDE68A]",
  },
  PRUNED: {
    label: "Pruned",
    cls: "bg-[#FFF1F2] text-[#BE123C] border-[#FECDD3]",
  },
};

function StatusIcon({ status }: { status: ClaimStatus }) {
  if (status === "VERIFIED")
    return <CheckCircle size={15} weight="fill" className="text-[#166534] shrink-0" aria-hidden="true" />;
  if (status === "PARTIAL")
    return <Warning size={15} weight="fill" className="text-[#B45309] shrink-0" aria-hidden="true" />;
  return <XCircle size={15} weight="fill" className="text-[#BE123C] shrink-0" aria-hidden="true" />;
}

export function VerifiedBrief({
  question,
  claims,
  cardMap,
  selectedClaimId,
  selectedBranchId,
  showPruned,
  onTogglePruned,
  onSelectClaim,
}: Props) {
  const verifiedCount = claims.filter((c) => c.status === "VERIFIED").length;
  const partialCount = claims.filter((c) => c.status === "PARTIAL").length;
  const prunedCount = claims.filter((c) => c.status === "PRUNED").length;

  const visibleClaims = claims.filter((claim) => {
    if (!showPruned && claim.status === "PRUNED") return false;
    if (selectedBranchId) {
      return claim.branch_ids.includes(selectedBranchId);
    }
    return true;
  });

  return (
    <article className="print-full rounded-lg border border-[#E2E0D8] bg-white p-5 sm:p-7">
      <div className="flex flex-wrap items-start justify-between gap-3 pb-4 border-b border-[#E2E0D8]">
        <div className="min-w-0 max-w-[65ch]">
          <h2 className="font-editorial text-2xl sm:text-[26px] font-medium leading-tight tracking-[-0.02em] text-[#18181B]">
            Verified brief
          </h2>
          <p className="mt-1.5 text-sm text-[#52525B] leading-relaxed">
            {question}
          </p>
        </div>

        <button
          type="button"
          onClick={onTogglePruned}
          className="no-print ui-pill inline-flex items-center gap-1.5 rounded-md border border-[#E2E0D8] bg-[#F7F6F2] px-3 py-1.5 text-xs font-medium text-[#18181B] hover:bg-[#F1EFE9]"
        >
          {showPruned ? (
            <>
              <EyeSlash size={14} aria-hidden="true" />
              Clean brief
            </>
          ) : (
            <>
              <Eye size={14} aria-hidden="true" />
              Show pruned ({prunedCount})
            </>
          )}
        </button>
      </div>

      <div className="flex flex-wrap items-center gap-2 py-3 border-b border-[#E2E0D8]/70">
        <span className="ui-pill font-data text-[11px] px-2 py-0.5 rounded border border-[#BBF7D0] bg-[#ECFDF5] text-[#166534]">
          {verifiedCount} verified
        </span>
        <span className="ui-pill font-data text-[11px] px-2 py-0.5 rounded border border-[#FDE68A] bg-[#FFFBEB] text-[#B45309]">
          {partialCount} partial
        </span>
        <span className="ui-pill font-data text-[11px] px-2 py-0.5 rounded border border-[#FECDD3] bg-[#FFF1F2] text-[#BE123C]">
          {prunedCount} pruned
        </span>
      </div>

      {visibleClaims.length === 0 ? (
        <div className="py-10 text-center">
          <p className="text-sm text-[#52525B]">
            No claims match the current filter. Select all branches or run a
            new investigation.
          </p>
        </div>
      ) : (
        <ul className="divide-y divide-[#E2E0D8]/70 mt-1">
          {visibleClaims.map((claim) => {
            const isSelected = selectedClaimId === claim.id;
            const isPruned = claim.status === "PRUNED";
            const badge = STATUS_BADGE[claim.status];
            const sourceLabels = Array.from(
              new Set(
                claim.evidence_card_ids
                  .map((id) => {
                    const card = cardMap.get(id);
                    return card ? `${card.source_code} · c${card.chunk_index}` : null;
                  })
                  .filter((label): label is string => Boolean(label)),
              ),
            );

            return (
              <li key={claim.id} className="py-3">
                <button
                  type="button"
                  onClick={() => onSelectClaim(claim.id)}
                  className={`w-full text-left rounded-md px-3 py-2.5 transition-colors border ${
                    isSelected
                      ? isPruned
                        ? "border-[#FECDD3] bg-[#FFF1F2]"
                        : "border-[#0E7490] bg-[#ECFEFF]/30"
                      : "border-transparent hover:bg-[#F7F6F2]"
                  }`}
                >
                  <div className="flex items-start gap-2.5">
                    <span className="mt-1">
                      <StatusIcon status={claim.status} />
                    </span>
                    <div className="min-w-0 flex-1 max-w-[68ch]">
                      <p
                        className={`font-editorial text-[17px] leading-[1.6] ${
                          isPruned
                            ? "line-through decoration-[#BE123C] decoration-[1.5px] text-[#52525B]"
                            : "text-[#18181B]"
                        }`}
                      >
                        {claim.text}
                      </p>

                      <div className="mt-2 flex flex-wrap items-center gap-1.5">
                        <span
                          className={`ui-pill font-data text-[10px] px-1.5 py-0.5 rounded border ${badge.cls}`}
                        >
                          {badge.label}
                        </span>
                        <span className="ui-pill font-data text-[10px] px-1.5 py-0.5 rounded border border-[#E2E0D8] bg-[#F7F6F2] text-[#52525B]">
                          overlap {claim.overlap_score.toFixed(2)}
                        </span>
                        {sourceLabels.map((label) => (
                          <span
                            key={label}
                            className="ui-pill font-data text-[10px] px-1.5 py-0.5 rounded border border-[#E2E0D8] bg-white text-[#18181B]"
                          >
                            {label}
                          </span>
                        ))}
                        {isPruned && claim.unmatched_numbers.length > 0 ? (
                          <span className="ui-pill font-data text-[10px] text-[#BE123C]">
                            unbacked: {claim.unmatched_numbers.join(", ")}
                          </span>
                        ) : null}
                      </div>

                      {isSelected ? (
                        <p className="mt-2 text-xs text-[#52525B] leading-relaxed">
                          {claim.reason}
                        </p>
                      ) : null}
                    </div>
                  </div>
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </article>
  );
}
