"use client";

import { useMemo, useState } from "react";
import type { BriefClaim, CitationEdge, ClaimStatus, EvidenceCard } from "@/lib/types";

interface Props {
  claims: BriefClaim[];
  edges: CitationEdge[];
  cardMap: Map<string, EvidenceCard>;
}

const EDGE_COLOR: Record<ClaimStatus, string> = {
  VERIFIED: "#166534",
  PARTIAL: "#B45309",
  PRUNED: "#BE123C",
};

function truncate(value: string, max: number): string {
  return value.length > max ? `${value.slice(0, max - 1)}...` : value;
}

export function CitationGraphSvg({ claims, edges, cardMap }: Props) {
  const [activeClaimId, setActiveClaimId] = useState<string | null>(null);
  const [activeSourceCode, setActiveSourceCode] = useState<string | null>(null);

  const uniqueSources = useMemo(() => {
    const map = new Map<
      string,
      { code: string; title: string; domain: string; chunks: Set<number> }
    >();
    for (const card of cardMap.values()) {
      const existing = map.get(card.source_code);
      if (!existing) {
        map.set(card.source_code, {
          code: card.source_code,
          title: card.doc_title,
          domain: card.domain_tag,
          chunks: new Set([card.chunk_index]),
        });
      } else {
        existing.chunks.add(card.chunk_index);
      }
    }
    return Array.from(map.values()).map((src) => ({
      ...src,
      chunkLabel: Array.from(src.chunks)
        .sort((a, b) => a - b)
        .map((c) => `c${c}`)
        .join(","),
    }));
  }, [cardMap]);

  const width = 920;
  const rowGap = 54;
  const topPad = 42;
  const rows = Math.max(claims.length, uniqueSources.length, 1);
  const height = Math.max(260, topPad + rows * rowGap + 24);

  const claimPositions = new Map<string, { x: number; y: number }>();
  claims.forEach((claim, i) => {
    claimPositions.set(claim.id, { x: 300, y: topPad + i * rowGap + 18 });
  });

  const sourcePositions = new Map<string, { x: number; y: number }>();
  uniqueSources.forEach((src, i) => {
    sourcePositions.set(src.code, { x: 620, y: topPad + i * rowGap + 18 });
  });

  const isHighlighted = (edge: CitationEdge): boolean => {
    const src = cardMap.get(edge.evidence_card_id);
    if (!activeClaimId && !activeSourceCode) return true;
    if (activeClaimId && edge.claim_id === activeClaimId) return true;
    if (activeSourceCode && src?.source_code === activeSourceCode) return true;
    return false;
  };

  return (
    <div className="rounded-lg border border-[#E2E0D8] bg-white p-4 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-2 pb-4 border-b border-[#E2E0D8]">
        <h2 className="font-editorial text-xl font-medium text-[#18181B]">
          Claim-to-source graph
        </h2>
        {(activeClaimId || activeSourceCode) ? (
          <button
            type="button"
            onClick={() => {
              setActiveClaimId(null);
              setActiveSourceCode(null);
            }}
            className="ui-pill rounded border border-[#E2E0D8] bg-[#F7F6F2] px-2.5 py-1 text-xs text-[#52525B] hover:text-[#18181B]"
          >
            Clear selection
          </button>
        ) : (
          <span className="font-data text-xs text-[#52525B]">
            {claims.length} claims / {uniqueSources.length} sources / {edges.length} edges
          </span>
        )}
      </div>

      <div className="mt-3 overflow-x-auto scrollbar-warm">
        <svg
          viewBox={`0 0 ${width} ${height}`}
          className="w-full min-w-[680px] h-auto"
          role="img"
          aria-label="Interactive bipartite graph linking synthesized brief claims to source documents"
        >
          <text x="16" y="22" className="font-data" fontSize="11" fill="#52525B">
            BRIEF CLAIMS
          </text>
          <text x="620" y="22" className="font-data" fontSize="11" fill="#52525B">
            SOURCE DOCUMENTS
          </text>

          {/* Curved bipartite edges */}
          {edges.map((edge) => {
            const p1 = claimPositions.get(edge.claim_id);
            const srcCard = cardMap.get(edge.evidence_card_id);
            const p2 = srcCard ? sourcePositions.get(srcCard.source_code) : undefined;
            if (!p1 || !p2) return null;
            const active = isHighlighted(edge);
            const stroke = EDGE_COLOR[edge.status] ?? "#0E7490";
            return (
              <path
                key={edge.id}
                d={`M ${p1.x} ${p1.y} C ${p1.x + 120} ${p1.y}, ${p2.x - 120} ${p2.y}, ${p2.x} ${p2.y}`}
                fill="none"
                stroke={stroke}
                strokeWidth={active && (activeClaimId || activeSourceCode) ? 2.2 : 1.3}
                strokeOpacity={active ? (activeClaimId || activeSourceCode ? 0.92 : 0.45) : 0.1}
              />
            );
          })}

          {/* Left column: claim nodes */}
          {claims.map((claim, idx) => {
            const pos = { x: 16, y: topPad + idx * rowGap };
            const selected = activeClaimId === claim.id;
            const dotColor = EDGE_COLOR[claim.status];
            return (
              <g
                key={claim.id}
                role="button"
                tabIndex={0}
                onClick={() => {
                  setActiveSourceCode(null);
                  setActiveClaimId(selected ? null : claim.id);
                }}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    setActiveSourceCode(null);
                    setActiveClaimId(selected ? null : claim.id);
                  }
                }}
                style={{ cursor: "pointer" }}
              >
                <rect
                  x={pos.x}
                  y={pos.y}
                  width={284}
                  height={36}
                  rx={6}
                  fill={selected ? "#ECFEFF" : "#F7F6F2"}
                  stroke={selected ? "#0E7490" : "#E2E0D8"}
                  strokeWidth={selected ? 1.5 : 1}
                />
                <circle cx={pos.x + 14} cy={pos.y + 18} r={4.5} fill={dotColor} />
                <text
                  x={pos.x + 26}
                  y={pos.y + 22}
                  fontSize="12"
                  fill={claim.status === "PRUNED" ? "#52525B" : "#18181B"}
                  textDecoration={claim.status === "PRUNED" ? "line-through" : undefined}
                >
                  {truncate(claim.text, 34)}
                </text>
              </g>
            );
          })}

          {/* Right column: source nodes */}
          {uniqueSources.map((src, idx) => {
            const pos = { x: 620, y: topPad + idx * rowGap };
            const selected = activeSourceCode === src.code;
            return (
              <g
                key={src.code}
                role="button"
                tabIndex={0}
                onClick={() => {
                  setActiveClaimId(null);
                  setActiveSourceCode(selected ? null : src.code);
                }}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    setActiveClaimId(null);
                    setActiveSourceCode(selected ? null : src.code);
                  }
                }}
                style={{ cursor: "pointer" }}
              >
                <rect
                  x={pos.x}
                  y={pos.y}
                  width={284}
                  height={36}
                  rx={6}
                  fill={selected ? "#ECFDF5" : "#FFFFFF"}
                  stroke={selected ? "#166534" : "#E2E0D8"}
                  strokeWidth={selected ? 1.5 : 1}
                />
                <text
                  x={pos.x + 12}
                  y={pos.y + 16}
                  className="font-data"
                  fontSize="10.5"
                  fontWeight="500"
                  fill="#0E7490"
                >
                  {src.code} · {src.chunkLabel}
                </text>
                <text x={pos.x + 12} y={pos.y + 29} fontSize="11.5" fill="#18181B">
                  {truncate(src.title, 36)}
                </text>
              </g>
            );
          })}
        </svg>
      </div>
    </div>
  );
}
