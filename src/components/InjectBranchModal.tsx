"use client";

import { useEffect, useState } from "react";
import { X } from "@phosphor-icons/react";

interface Props {
  open: boolean;
  remainingSlots: number;
  submitting: boolean;
  error?: string | null;
  onClose: () => void;
  onSubmit: (angle: string, query?: string) => Promise<void>;
}

const SUGGESTED_ANGLES = [
  "SOC 2 encryption controls",
  "Vendor exit portability",
  "GDPR Article 17 erasure",
  "Batch backfill ops risk",
];

export function InjectBranchModal({
  open,
  remainingSlots,
  submitting,
  error,
  onClose,
  onSubmit,
}: Props) {
  const [angle, setAngle] = useState("");
  const [query, setQuery] = useState("");

  useEffect(() => {
    if (!open) return;
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  async function handleFormSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!angle.trim()) return;
    await onSubmit(angle.trim(), query.trim() || undefined);
    setAngle("");
    setQuery("");
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#18181B]/35 p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="inject-modal-title"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="w-full max-w-lg rounded-lg border border-[#E2E0D8] bg-white p-6 shadow-lg">
        <div className="flex items-start justify-between gap-4">
          <h2
            id="inject-modal-title"
            className="font-editorial text-2xl font-medium tracking-[-0.02em] text-[#18181B]"
          >
            Inject research angle
          </h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close inject angle dialog"
            className="rounded-md p-1.5 text-[#52525B] hover:bg-[#F1EFE9] hover:text-[#18181B]"
          >
            <X size={18} />
          </button>
        </div>

        <p className="mt-1.5 text-sm text-[#52525B]">
          Runs one new isolated branch and updates the brief without re-running
          finished sibling branches. Slots remaining:{" "}
          <span className="font-data text-[#18181B]">{remainingSlots}</span>.
        </p>

        <form onSubmit={handleFormSubmit} className="mt-4 space-y-4">
          <div>
            <label
              htmlFor="inject-angle-input"
              className="block text-sm font-medium text-[#18181B]"
            >
              Research angle
            </label>
            <input
              id="inject-angle-input"
              type="text"
              required
              autoFocus
              minLength={3}
              maxLength={300}
              value={angle}
              onChange={(e) => setAngle(e.target.value)}
              placeholder="e.g., SOC 2 encryption and key rotation"
              className="mt-1.5 w-full rounded-md border border-[#E2E0D8] bg-[#F7F6F2] px-3 py-2 text-sm text-[#18181B] placeholder:text-[#66666E] focus:bg-white"
            />
          </div>

          <div className="flex flex-wrap gap-1.5">
            {SUGGESTED_ANGLES.map((preset) => (
              <button
                key={preset}
                type="button"
                onClick={() => setAngle(preset)}
                className="ui-pill rounded border border-[#E2E0D8] bg-[#F7F6F2] px-2.5 py-1 text-xs text-[#52525B] hover:border-[#C9C6BC] hover:text-[#18181B]"
              >
                {preset}
              </button>
            ))}
          </div>

          <div>
            <label
              htmlFor="inject-query-input"
              className="block text-sm font-medium text-[#18181B]"
            >
              Search focus (optional)
            </label>
            <input
              id="inject-query-input"
              type="text"
              maxLength={300}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Optional terms for hybrid vector and lexical search"
              className="mt-1.5 w-full rounded-md border border-[#E2E0D8] bg-[#F7F6F2] px-3 py-2 text-sm text-[#18181B] placeholder:text-[#66666E] focus:bg-white"
            />
          </div>

          {error ? (
            <p
              role="alert"
              className="rounded-md border border-[#FECDD3] bg-[#FFF1F2] px-3 py-2 text-xs text-[#BE123C]"
            >
              {error}
            </p>
          ) : null}

          <div className="flex items-center justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="ui-pill rounded-md border border-[#E2E0D8] bg-white px-4 py-2 text-sm font-medium text-[#52525B] hover:bg-[#F1EFE9]"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting || angle.trim().length < 3}
              className="ui-pill rounded-md bg-[#18181B] px-4 py-2 text-sm font-medium text-white hover:bg-[#27272A] disabled:opacity-50"
            >
              {submitting ? "Running branch..." : "Run injected angle"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
