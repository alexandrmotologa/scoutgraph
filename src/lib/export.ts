import type { EvidenceCard, RunRecord } from "./types";

function escapeCsvCell(value: string | number | boolean): string {
  const str = String(value ?? "");
  if (str.includes(",") || str.includes('"') || str.includes("\n")) {
    return `"${str.replace(/"/g, '""')}"`;
  }
  return str;
}

export function buildCardMap(run: RunRecord): Map<string, EvidenceCard> {
  const map = new Map<string, EvidenceCard>();
  for (const branch of run.branches) {
    for (const card of branch.evidence_cards) {
      map.set(card.id, card);
    }
  }
  return map;
}

export function buildCleanMarkdown(run: RunRecord): string {
  const cardMap = buildCardMap(run);
  const lines: string[] = [
    `# ${run.question}`,
    "",
    `Run ID: ${run.run_id}`,
    `Context quarantine savings: ${(run.quarantine_ratio * 100).toFixed(1)}% (${run.raw_tokens} raw tokens -> ${run.handoff_tokens} handoff tokens)`,
    `Active branches: ${run.branches.filter((b) => b.status !== "CANCELLED_BY_USER").length} / ${run.branches.length}`,
    "",
    "## Verified Brief",
    "",
  ];

  const surviving = run.brief_claims.filter((c) => c.status !== "PRUNED");
  if (surviving.length === 0) {
    lines.push("No claims survived verification.");
  } else {
    for (const claim of surviving) {
      const refs = Array.from(
        new Set(
          claim.evidence_card_ids
            .map((id) => cardMap.get(id)?.source_code)
            .filter((code): code is string => Boolean(code)),
        ),
      );
      const refText = refs.length ? ` [${refs.join(", ")}]` : "";
      const prefix = claim.status === "PARTIAL" ? "[Partial] " : "";
      lines.push(`- ${prefix}${claim.text}${refText}`);
    }
  }

  const sources = new Map<string, EvidenceCard>();
  for (const claim of surviving) {
    for (const id of claim.evidence_card_ids) {
      const card = cardMap.get(id);
      if (card && !sources.has(card.source_code)) {
        sources.set(card.source_code, card);
      }
    }
  }

  if (sources.size > 0) {
    lines.push("", "## Sources", "");
    for (const card of sources.values()) {
      lines.push(`- **${card.source_code}** (${card.published_date}) ${card.doc_title}: "${card.verbatim_quote}"`);
    }
  }

  return lines.join("\n");
}

export function buildCitationCsv(run: RunRecord): string {
  const cardMap = buildCardMap(run);
  const header = [
    "claim_id",
    "section",
    "status",
    "overlap_score",
    "numeric_match",
    "claim_text",
    "source_codes",
    "branch_angles",
    "verbatim_quotes",
    "reason",
  ];
  const rows: string[] = [header.join(",")];

  for (const claim of run.brief_claims) {
    const cards = claim.evidence_card_ids
      .map((id) => cardMap.get(id))
      .filter((c): c is EvidenceCard => Boolean(c));
    const sourceCodes = Array.from(new Set(cards.map((c) => c.source_code))).join(" | ");
    const angles = Array.from(new Set(cards.map((c) => c.angle))).join(" | ");
    const quotes = cards.map((c) => c.verbatim_quote).join(" | ");
    rows.push(
      [
        claim.id,
        claim.section,
        claim.status,
        claim.overlap_score.toFixed(2),
        claim.numeric_match,
        claim.text,
        sourceCodes,
        angles,
        quotes,
        claim.reason,
      ]
        .map(escapeCsvCell)
        .join(","),
    );
  }
  return rows.join("\n");
}

export function downloadTextFile(filename: string, content: string, mimeType: string): void {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}
