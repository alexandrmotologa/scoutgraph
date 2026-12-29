"use client";

import { useEffect, useState } from "react";
import { FileText, MagnifyingGlass, CheckCircle, Warning, XCircle } from "@phosphor-icons/react";
import { verifyCustomClaim } from "@/lib/api";
import type { ArtifactSummary, BranchRecord, BriefClaim, EvidenceCard } from "@/lib/types";

interface Props {
  runId: string;
  selectedClaim: BriefClaim | null;
  branches: BranchRecord[];
  cardMap: Map<string, EvidenceCard>;
  artifacts: ArtifactSummary[];
  selectedBranchId: string | null;
}

export function SourceInspector({
  runId,
  selectedClaim,
  branches,
  cardMap,
  artifacts,
  selectedBranchId,
}: Props) {
  const [tab, setTab] = useState<"quotes" | "artifacts">("quotes");
  const [testInput, setTestInput] = useState("");
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<BriefClaim | null>(null);
  const [testError, setTestError] = useState<string | null>(null);

  useEffect(() => {
    setTestInput("");
    setTestResult(null);
    setTestError(null);
  }, [runId]);

  const branchMap = new Map(branches.map((b) => [b.id, b]));

  const linkedCards: EvidenceCard[] = selectedClaim
    ? selectedClaim.evidence_card_ids
        .map((id) => cardMap.get(id))
        .filter((c): c is EvidenceCard => Boolean(c))
    : [];

  const allActiveCards: EvidenceCard[] = branches
    .filter((b) => b.status === "COMPLETED")
    .filter((b) => !selectedBranchId || b.id === selectedBranchId)
    .flatMap((b) => b.evidence_cards);

  const displayedCards = selectedClaim
    ? selectedClaim.status === "PRUNED"
      ? []
      : linkedCards
    : allActiveCards;

  const displayedArtifacts = selectedBranchId
    ? artifacts.filter((a) => a.branch_id === selectedBranchId)
    : artifacts;

  async function handleVerifyClaim(e: React.FormEvent) {
    e.preventDefault();
    if (testInput.trim().length < 8) return;
    setTesting(true);
    setTestError(null);
    try {
      const res = await verifyCustomClaim(runId, testInput.trim());
      setTestResult(res.claim);
    } catch (err) {
      setTestError(err instanceof Error ? err.message : "Could not verify claim.");
    } finally {
      setTesting(false);
    }
  }

  return (
    <aside className="no-print space-y-4">
      <div className="rounded-lg border border-[#E2E0D8] bg-white p-5">
        <div className="flex items-center justify-between gap-2 pb-3 border-b border-[#E2E0D8]">
          <h3 className="font-editorial text-xl font-medium text-[#18181B]">
            Source reader
          </h3>
          <div className="flex items-center gap-1 rounded-md border border-[#E2E0D8] bg-[#F7F6F2] p-0.5">
            <button
              type="button"
              onClick={() => setTab("quotes")}
              className={`ui-pill rounded px-2.5 py-1 text-xs font-medium transition-colors ${
                tab === "quotes"
                  ? "bg-white text-[#18181B] border border-[#E2E0D8]"
                  : "text-[#52525B] border border-transparent hover:text-[#18181B]"
              }`}
            >
              Quotes ({displayedCards.length})
            </button>
            <button
              type="button"
              onClick={() => setTab("artifacts")}
              className={`ui-pill rounded px-2.5 py-1 text-xs font-medium transition-colors ${
                tab === "artifacts"
                  ? "bg-white text-[#18181B] border border-[#E2E0D8]"
                  : "text-[#52525B] border border-transparent hover:text-[#18181B]"
              }`}
            >
              Artifacts ({displayedArtifacts.length})
            </button>
          </div>
        </div>

        {tab === "quotes" ? (
          <div className="mt-4 space-y-3 max-h-[540px] overflow-y-auto scrollbar-warm pr-1">
            {selectedClaim && selectedClaim.status === "PRUNED" ? (
              <div className="rounded-md border border-[#FECDD3] bg-[#FFF1F2] p-4">
                <p className="text-sm font-medium text-[#BE123C]">
                  No supporting source quotes
                </p>
                <p className="mt-1.5 text-xs text-[#52525B] leading-relaxed">
                  {selectedClaim.reason}
                </p>
              </div>
            ) : displayedCards.length === 0 ? (
              <p className="py-6 text-sm text-[#52525B]">
                Select any sentence in the brief to view its verbatim source
                chunk and originating branch.
              </p>
            ) : (
              displayedCards.map((card) => {
                const origin = branchMap.get(card.branch_id);
                return (
                  <div
                    key={card.id}
                    className="rounded-md border border-[#E2E0D8] bg-[#F7F6F2]/70 p-4 space-y-2.5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="ui-pill font-data text-[11px] font-medium px-2 py-0.5 rounded border border-[#E2E0D8] bg-white text-[#18181B]">
                        {card.source_code} · c{card.chunk_index}
                      </span>
                      <span className="ui-pill font-data text-[11px] text-[#52525B]">
                        conf {Math.round(card.confidence * 100)}%
                      </span>
                    </div>

                    <div className="flex items-start gap-2">
                      <FileText size={16} className="text-[#52525B] mt-0.5 shrink-0" aria-hidden="true" />
                      <p className="text-sm font-medium text-[#18181B] leading-snug">
                        {card.doc_title}
                      </p>
                    </div>

                    <blockquote className="font-editorial italic text-[15px] leading-relaxed text-[#18181B] rounded border border-[#E2E0D8] bg-white px-3 py-2.5">
                      {card.verbatim_quote}
                    </blockquote>

                    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-[#52525B]">
                      <span>{card.domain_tag}</span>
                      <span className="font-data">{card.published_date}</span>
                      {origin ? (
                        <span className="text-[#0E7490]">{origin.angle}</span>
                      ) : null}
                    </div>
                  </div>
                );
              })
            )}
          </div>
        ) : (
          <div className="mt-4 space-y-2.5 max-h-[540px] overflow-y-auto scrollbar-warm pr-1">
            {displayedArtifacts.length === 0 ? (
              <p className="py-6 text-sm text-[#52525B]">
                No offloaded raw artifacts recorded for this selection.
              </p>
            ) : (
              displayedArtifacts.map((art) => (
                <div
                  key={art.id}
                  className="rounded-md border border-[#E2E0D8] bg-[#F7F6F2]/70 p-3 space-y-1.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-medium text-[#18181B] truncate">
                      {art.source_title}
                    </span>
                    <span className="ui-pill font-data text-[10px] px-1.5 py-0.5 rounded border border-[#E2E0D8] bg-white text-[#52525B]">
                      {art.raw_tokens} tok
                    </span>
                  </div>
                  <p className="text-xs text-[#52525B] leading-relaxed">
                    {art.preview}
                  </p>
                  <p className="font-data text-[10px] text-[#66666E]">
                    {art.chunk_id.includes(":")
                      ? `chunk ${art.chunk_id.split(":").slice(1).join(":")} · quarantined`
                      : `quarantined chunk ${art.chunk_id}`}
                  </p>
                </div>
              ))
            )}
          </div>
        )}
      </div>

      {/* Interactive custom claim verification */}
      <div className="rounded-lg border border-[#E2E0D8] bg-white p-5">
        <h3 className="font-editorial text-lg font-medium text-[#18181B]">
          Verify custom claim
        </h3>
        <form onSubmit={handleVerifyClaim} className="mt-3 space-y-2.5">
          <label htmlFor="verify-claim-input" className="sr-only">
            Enter a claim sentence to test against active evidence cards
          </label>
          <textarea
            id="verify-claim-input"
            rows={2}
            maxLength={500}
            value={testInput}
            onChange={(e) => setTestInput(e.target.value)}
            placeholder="Paste any statement with numbers to test grounding..."
            className="w-full rounded-md border border-[#E2E0D8] bg-[#F7F6F2] px-3 py-2 text-sm text-[#18181B] placeholder:text-[#66666E] focus:bg-white resize-none"
          />
          <button
            type="submit"
            disabled={testing || testInput.trim().length < 8}
            className="ui-pill inline-flex items-center gap-1.5 rounded-md border border-[#E2E0D8] bg-[#F7F6F2] px-3 py-1.5 text-xs font-medium text-[#18181B] hover:bg-[#F1EFE9] disabled:opacity-50"
          >
            <MagnifyingGlass size={14} aria-hidden="true" />
            {testing ? "Checking..." : "Check claim"}
          </button>
        </form>

        {testError ? (
          <p role="alert" className="mt-2.5 text-xs text-[#BE123C]">
            {testError}
          </p>
        ) : null}

        {testResult ? (
          <div
            className={`mt-3 rounded-md border p-3 text-xs space-y-1.5 ${
              testResult.status === "VERIFIED"
                ? "border-[#BBF7D0] bg-[#ECFDF5]"
                : testResult.status === "PARTIAL"
                  ? "border-[#FDE68A] bg-[#FFFBEB]"
                  : "border-[#FECDD3] bg-[#FFF1F2]"
            }`}
          >
            <div className="flex items-center gap-1.5 font-medium text-[#18181B]">
              {testResult.status === "VERIFIED" ? (
                <CheckCircle size={14} weight="fill" className="text-[#166534]" aria-hidden="true" />
              ) : testResult.status === "PARTIAL" ? (
                <Warning size={14} weight="fill" className="text-[#B45309]" aria-hidden="true" />
              ) : (
                <XCircle size={14} weight="fill" className="text-[#BE123C]" aria-hidden="true" />
              )}
              <span>{testResult.status}</span>
              <span className="font-data text-[#52525B]">
                (overlap {testResult.overlap_score.toFixed(2)})
              </span>
            </div>
            <p className="text-[#52525B] leading-relaxed">{testResult.reason}</p>
          </div>
        ) : null}
      </div>
    </aside>
  );
}
