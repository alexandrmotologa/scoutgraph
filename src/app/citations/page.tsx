"use client";

import Link from "next/link";
import { Suspense, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import { DownloadSimple, Printer } from "@phosphor-icons/react";
import { CitationGraphSvg } from "@/components/CitationGraphSvg";
import { fetchRun, fetchRuns } from "@/lib/api";
import {
  buildCardMap,
  buildCitationCsv,
  buildCleanMarkdown,
  downloadTextFile,
} from "@/lib/export";
import type { ClaimStatus, RunRecord } from "@/lib/types";

function CitationsContent() {
  const searchParams = useSearchParams();
  const requestedRunId = searchParams.get("run");

  const [runs, setRuns] = useState<RunRecord[]>([]);
  const [selectedRun, setSelectedRun] = useState<RunRecord | null>(null);
  const [statusFilter, setStatusFilter] = useState<"ALL" | ClaimStatus>("ALL");
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setErrorMsg(null);
      try {
        const list = await fetchRuns(20);
        if (!active) return;
        setRuns(list);
        if (requestedRunId) {
          const found = list.find((r) => r.run_id === requestedRunId);
          if (found) {
            setSelectedRun(found);
          } else {
            const direct = await fetchRun(requestedRunId);
            if (active) setSelectedRun(direct);
          }
        } else if (list.length > 0) {
          setSelectedRun(list[0]);
        }
      } catch (err) {
        if (active) {
          setErrorMsg(
            err instanceof Error
              ? err.message
              : "Could not load citation matrix.",
          );
        }
      } finally {
        if (active) setLoading(false);
      }
    }
    load();
    return () => {
      active = false;
    };
  }, [requestedRunId]);

  const cardMap = useMemo(
    () => (selectedRun ? buildCardMap(selectedRun) : new Map()),
    [selectedRun],
  );

  const filteredClaims = useMemo(() => {
    if (!selectedRun) return [];
    if (statusFilter === "ALL") return selectedRun.brief_claims;
    return selectedRun.brief_claims.filter((c) => c.status === statusFilter);
  }, [selectedRun, statusFilter]);

  function handleExportMarkdown() {
    if (!selectedRun) return;
    downloadTextFile(
      `${selectedRun.run_id}-brief.md`,
      buildCleanMarkdown(selectedRun),
      "text/markdown;charset=utf-8",
    );
  }

  function handleExportCsv() {
    if (!selectedRun) return;
    downloadTextFile(
      `${selectedRun.run_id}-citations.csv`,
      buildCitationCsv(selectedRun),
      "text/csv;charset=utf-8",
    );
  }

  if (loading) {
    return (
      <div className="rounded-lg border border-[#E2E0D8] bg-white p-8 text-center">
        <p className="text-sm text-[#52525B]">Loading citation matrix...</p>
      </div>
    );
  }

  if (errorMsg) {
    return (
      <div
        role="alert"
        className="rounded-lg border border-[#FECDD3] bg-[#FFF1F2] p-6 text-sm text-[#BE123C]"
      >
        {errorMsg}
      </div>
    );
  }

  if (!selectedRun) {
    return (
      <div className="rounded-lg border border-[#E2E0D8] bg-white p-10 text-center space-y-3">
        <h1 className="font-editorial text-2xl font-medium text-[#18181B]">
          No research runs yet
        </h1>
        <p className="text-sm text-[#52525B]">
          Run a deep-research question first to inspect its claim-to-source
          matrix and export verified briefs.
        </p>
        <Link
          href="/"
          className="ui-pill inline-block rounded-md bg-[#18181B] px-4 py-2 text-sm font-medium text-white hover:bg-[#27272A]"
        >
          Open research desk
        </Link>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0 max-w-2xl">
          <h1
            className="font-editorial font-medium tracking-[-0.025em] text-[#18181B]"
            style={{ fontSize: "clamp(1.6rem, 2.6vw, 2.2rem)" }}
          >
            Citations & audit export
          </h1>
          <p className="mt-1 text-sm text-[#52525B] leading-relaxed">
            {selectedRun.question}
          </p>
        </div>

        <div className="no-print flex flex-wrap items-center gap-2 shrink-0">
          {runs.length > 1 ? (
            <select
              aria-label="Select research run"
              value={selectedRun.run_id}
              onChange={(e) => {
                const match = runs.find((r) => r.run_id === e.target.value);
                if (match) setSelectedRun(match);
              }}
              className="rounded-md border border-[#E2E0D8] bg-white px-3 py-2 text-xs text-[#18181B] max-w-[220px]"
            >
              {runs.map((r) => (
                <option key={r.run_id} value={r.run_id}>
                  {r.question.slice(0, 42)}
                </option>
              ))}
            </select>
          ) : null}

          <button
            type="button"
            onClick={handleExportMarkdown}
            className="ui-pill inline-flex items-center gap-1.5 rounded-md border border-[#E2E0D8] bg-white px-3 py-2 text-xs font-medium text-[#18181B] hover:bg-[#F1EFE9]"
          >
            <DownloadSimple size={14} aria-hidden="true" />
            Markdown
          </button>
          <button
            type="button"
            onClick={handleExportCsv}
            className="ui-pill inline-flex items-center gap-1.5 rounded-md border border-[#E2E0D8] bg-white px-3 py-2 text-xs font-medium text-[#18181B] hover:bg-[#F1EFE9]"
          >
            <DownloadSimple size={14} aria-hidden="true" />
            CSV audit
          </button>
          <button
            type="button"
            onClick={() => window.print()}
            className="ui-pill inline-flex items-center gap-1.5 rounded-md bg-[#18181B] px-3 py-2 text-xs font-medium text-white hover:bg-[#27272A]"
          >
            <Printer size={14} aria-hidden="true" />
            Print A4
          </button>
        </div>
      </div>

      {/* Interactive Bipartite Graph */}
      <CitationGraphSvg
        claims={selectedRun.brief_claims}
        edges={selectedRun.citation_edges}
        cardMap={cardMap}
      />

      {/* Filterable Citation Audit Table */}
      <section className="print-full rounded-lg border border-[#E2E0D8] bg-white p-4 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-3 pb-4 border-b border-[#E2E0D8]">
          <h2 className="font-editorial text-xl font-medium text-[#18181B]">
            Claim verification matrix
          </h2>

          <div className="no-print flex flex-wrap items-center gap-1.5">
            {(["ALL", "VERIFIED", "PARTIAL", "PRUNED"] as const).map((key) => {
              const active = statusFilter === key;
              return (
                <button
                  key={key}
                  type="button"
                  onClick={() => setStatusFilter(key)}
                  className={`ui-pill rounded-md border px-2.5 py-1 text-xs font-medium transition-colors ${
                    active
                      ? "border-[#18181B] bg-[#18181B] text-white"
                      : "border-[#E2E0D8] bg-[#F7F6F2] text-[#52525B] hover:text-[#18181B]"
                  }`}
                >
                  {key === "ALL" ? "All" : key.charAt(0) + key.slice(1).toLowerCase()}
                </button>
              );
            })}
          </div>
        </div>

        <div className="mt-3 overflow-x-auto scrollbar-warm">
          <table className="w-full min-w-[740px] text-left border-collapse">
            <thead>
              <tr className="border-b border-[#E2E0D8] text-[11px] font-data uppercase text-[#52525B]">
                <th className="py-2.5 pr-4 font-medium">Status</th>
                <th className="py-2.5 pr-4 font-medium">Brief claim</th>
                <th className="py-2.5 pr-4 font-medium">Overlap</th>
                <th className="py-2.5 pr-4 font-medium">Sources & branch</th>
                <th className="py-2.5 font-medium">Verifier note</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E2E0D8]/70 text-sm">
              {filteredClaims.map((claim) => {
                const linkedCards = claim.evidence_card_ids
                  .map((id) => cardMap.get(id))
                  .filter((c): c is NonNullable<typeof c> => Boolean(c));
                const codes = Array.from(
                  new Set(linkedCards.map((c) => c.source_code)),
                );
                const angles = Array.from(
                  new Set(linkedCards.map((c) => c.angle)),
                );
                return (
                  <tr key={claim.id} className="align-top">
                    <td className="py-3 pr-4">
                      <span
                        className={`ui-pill font-data text-[10px] px-2 py-0.5 rounded border ${
                          claim.status === "VERIFIED"
                            ? "border-[#BBF7D0] bg-[#ECFDF5] text-[#166534]"
                            : claim.status === "PARTIAL"
                              ? "border-[#FDE68A] bg-[#FFFBEB] text-[#B45309]"
                              : "border-[#FECDD3] bg-[#FFF1F2] text-[#BE123C]"
                        }`}
                      >
                        {claim.status}
                      </span>
                    </td>
                    <td className="py-3 pr-4 max-w-[340px]">
                      <p
                        className={`font-editorial text-[15px] leading-snug ${
                          claim.status === "PRUNED"
                            ? "line-through decoration-[#BE123C] text-[#52525B]"
                            : "text-[#18181B]"
                        }`}
                      >
                        {claim.text}
                      </p>
                    </td>
                    <td className="py-3 pr-4 font-data text-xs text-[#52525B]">
                      {claim.overlap_score.toFixed(2)}
                    </td>
                    <td className="py-3 pr-4 text-xs text-[#52525B]">
                      {codes.length > 0 ? (
                        <div className="space-y-1">
                          <div className="flex flex-wrap gap-1">
                            {codes.map((code) => (
                              <span
                                key={code}
                                className="ui-pill font-data text-[10px] px-1.5 py-0.5 rounded border border-[#E2E0D8] bg-[#F7F6F2] text-[#18181B]"
                              >
                                {code}
                              </span>
                            ))}
                          </div>
                          <p className="text-[11px] text-[#0E7490]">
                            {angles.join(", ")}
                          </p>
                        </div>
                      ) : (
                        <span className="text-[#66666E]">None</span>
                      )}
                    </td>
                    <td className="py-3 text-xs text-[#52525B] max-w-[240px] leading-relaxed">
                      {claim.reason}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}

export default function CitationsPage() {
  return (
    <Suspense
      fallback={
        <div className="rounded-lg border border-[#E2E0D8] bg-white p-8 text-center text-sm text-[#52525B]">
          Loading citations...
        </div>
      }
    >
      <CitationsContent />
    </Suspense>
  );
}
