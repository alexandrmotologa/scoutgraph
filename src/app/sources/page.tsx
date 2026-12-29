"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { Plus, Trash, FileText, Globe } from "@phosphor-icons/react";
import {
  createSource,
  deleteSource,
  fetchHealth,
  fetchSources,
  importSourceUrl,
} from "@/lib/api";
import type { HealthInfo, SourceRecord } from "@/lib/types";

export default function SourcesPage() {
  const [sources, setSources] = useState<SourceRecord[]>([]);
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [domainFilter, setDomainFilter] = useState("ALL");

  const [showUpload, setShowUpload] = useState(false);
  const [title, setTitle] = useState("");
  const [domainTag, setDomainTag] = useState("Custom Notes");
  const [publishedDate, setPublishedDate] = useState("2026-12-29");
  const [content, setContent] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const [urlInput, setUrlInput] = useState("");
  const [importingUrl, setImportingUrl] = useState(false);

  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [srcList, info] = await Promise.all([
        fetchSources(100),
        fetchHealth().catch(() => null),
      ]);
      setSources(srcList);
      setHealth(info);
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Could not load source corpus.",
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const domains = useMemo(() => {
    const set = new Set<string>();
    for (const src of sources) set.add(src.domain_tag);
    return ["ALL", ...Array.from(set).sort()];
  }, [sources]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return sources.filter((src) => {
      if (domainFilter !== "ALL" && src.domain_tag !== domainFilter) return false;
      if (!q) return true;
      return (
        src.title.toLowerCase().includes(q) ||
        src.source_code.toLowerCase().includes(q) ||
        src.domain_tag.toLowerCase().includes(q) ||
        src.content.toLowerCase().includes(q)
      );
    });
  }, [sources, search, domainFilter]);

  async function handleUpload(e: React.FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const created = await createSource({
        title: title.trim(),
        domain_tag: domainTag.trim(),
        published_date: publishedDate,
        content: content.trim(),
      });
      setSources((prev) => [created, ...prev]);
      setTitle("");
      setContent("");
      setShowUpload(false);
      setSuccessMsg(
        `Indexed ${created.source_code} (${created.chunk_count} chunks, ${created.token_count} tokens).`,
      );
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Could not upload document.",
      );
    } finally {
      setSubmitting(false);
    }
  }

  async function handleUrlImport(e: React.FormEvent) {
    e.preventDefault();
    if (!urlInput.trim()) return;
    setImportingUrl(true);
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const created = await importSourceUrl({
        url: urlInput.trim(),
        domain_tag: domainTag.trim() || "Imported Web",
      });
      setSources((prev) => [created, ...prev]);
      setUrlInput("");
      setSuccessMsg(`Imported ${created.source_code} from HTTPS URL.`);
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Could not import URL.",
      );
    } finally {
      setImportingUrl(false);
    }
  }

  async function handleDelete(sourceId: string) {
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      await deleteSource(sourceId);
      setConfirmDeleteId(null);
      setSources((prev) => prev.filter((s) => s.id !== sourceId));
      setSuccessMsg("Custom source removed from workspace.");
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Could not remove source.",
      );
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1
            className="font-editorial font-medium tracking-[-0.025em] text-[#18181B]"
            style={{ fontSize: "clamp(1.6rem, 2.6vw, 2.2rem)" }}
          >
            Research corpus
          </h1>
          <p className="mt-1 text-sm text-[#52525B]">
            {sources.length} indexed dossiers ready for parallel hybrid search.
          </p>
        </div>

        <button
          type="button"
          onClick={() => setShowUpload((prev) => !prev)}
          className="ui-pill inline-flex items-center gap-1.5 rounded-md bg-[#18181B] px-4 py-2 text-sm font-medium text-white hover:bg-[#27272A]"
        >
          <Plus size={15} weight="bold" aria-hidden="true" />
          Add source
        </button>
      </div>

      {successMsg ? (
        <p
          role="status"
          className="rounded-md border border-[#BBF7D0] bg-[#ECFDF5] px-4 py-2.5 text-xs text-[#166534]"
        >
          {successMsg}
        </p>
      ) : null}

      {errorMsg ? (
        <p
          role="alert"
          className="rounded-md border border-[#FECDD3] bg-[#FFF1F2] px-4 py-2.5 text-xs text-[#BE123C]"
        >
          {errorMsg}
        </p>
      ) : null}

      {showUpload ? (
        <section className="rounded-lg border border-[#E2E0D8] bg-white p-5 sm:p-6 space-y-5">
          <h2 className="font-editorial text-xl font-medium text-[#18181B]">
            Upload Markdown or TXT notes
          </h2>
          <form onSubmit={handleUpload} className="space-y-4">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div className="sm:col-span-1">
                <label
                  htmlFor="source-title"
                  className="block text-xs font-medium text-[#18181B]"
                >
                  Title
                </label>
                <input
                  id="source-title"
                  type="text"
                  required
                  minLength={3}
                  maxLength={160}
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="EU failover cost memo"
                  className="mt-1 w-full rounded-md border border-[#E2E0D8] bg-[#F7F6F2] px-3 py-2 text-sm text-[#18181B] focus:bg-white"
                />
              </div>
              <div>
                <label
                  htmlFor="source-domain"
                  className="block text-xs font-medium text-[#18181B]"
                >
                  Domain tag
                </label>
                <input
                  id="source-domain"
                  type="text"
                  required
                  minLength={2}
                  maxLength={60}
                  value={domainTag}
                  onChange={(e) => setDomainTag(e.target.value)}
                  className="mt-1 w-full rounded-md border border-[#E2E0D8] bg-[#F7F6F2] px-3 py-2 text-sm text-[#18181B] focus:bg-white"
                />
              </div>
              <div>
                <label
                  htmlFor="source-date"
                  className="block text-xs font-medium text-[#18181B]"
                >
                  Published date
                </label>
                <input
                  id="source-date"
                  type="date"
                  required
                  value={publishedDate}
                  onChange={(e) => setPublishedDate(e.target.value)}
                  className="mt-1 w-full rounded-md border border-[#E2E0D8] bg-[#F7F6F2] px-3 py-2 text-sm text-[#18181B] focus:bg-white"
                />
              </div>
            </div>

            <div>
              <div className="flex items-center justify-between">
                <label
                  htmlFor="source-content"
                  className="block text-xs font-medium text-[#18181B]"
                >
                  Document text
                </label>
                <span className="font-data text-[11px] text-[#52525B]">
                  {content.length.toLocaleString()} / 30,000
                </span>
              </div>
              <textarea
                id="source-content"
                rows={6}
                required
                minLength={40}
                maxLength={30000}
                value={content}
                onChange={(e) => setContent(e.target.value)}
                placeholder="Paste research notes, benchmark metrics, or policy clauses..."
                className="mt-1 w-full rounded-md border border-[#E2E0D8] bg-[#F7F6F2] px-3 py-2 text-sm text-[#18181B] focus:bg-white"
              />
            </div>

            <div className="flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={() => setShowUpload(false)}
                className="ui-pill rounded-md border border-[#E2E0D8] bg-white px-4 py-2 text-sm font-medium text-[#52525B] hover:bg-[#F1EFE9]"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={submitting}
                className="ui-pill rounded-md bg-[#18181B] px-4 py-2 text-sm font-medium text-white hover:bg-[#27272A] disabled:opacity-50"
              >
                {submitting ? "Indexing..." : "Index document"}
              </button>
            </div>
          </form>

          {health?.url_ingest_enabled ? (
            <form
              onSubmit={handleUrlImport}
              className="pt-4 border-t border-[#E2E0D8] flex flex-wrap items-end gap-2"
            >
              <div className="flex-1 min-w-[220px]">
                <label
                  htmlFor="source-url-input"
                  className="block text-xs font-medium text-[#18181B]"
                >
                  HTTPS URL import
                </label>
                <input
                  id="source-url-input"
                  type="url"
                  required
                  value={urlInput}
                  onChange={(e) => setUrlInput(e.target.value)}
                  placeholder="https://example.com/benchmark.txt"
                  className="mt-1 w-full rounded-md border border-[#E2E0D8] bg-[#F7F6F2] px-3 py-2 text-sm text-[#18181B] focus:bg-white"
                />
              </div>
              <button
                type="submit"
                disabled={importingUrl}
                className="ui-pill inline-flex items-center gap-1.5 rounded-md border border-[#E2E0D8] bg-[#F7F6F2] px-3 py-2 text-sm font-medium text-[#18181B] hover:bg-[#F1EFE9]"
              >
                <Globe size={15} aria-hidden="true" />
                {importingUrl ? "Importing..." : "Import URL"}
              </button>
            </form>
          ) : null}
        </section>
      ) : null}

      {/* Filter & Search Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1.5">
          {domains.map((domain) => {
            const active = domainFilter === domain;
            return (
              <button
                key={domain}
                type="button"
                onClick={() => setDomainFilter(domain)}
                className={`ui-pill rounded-md border px-2.5 py-1 text-xs font-medium transition-colors ${
                  active
                    ? "border-[#18181B] bg-[#18181B] text-white"
                    : "border-[#E2E0D8] bg-white text-[#52525B] hover:text-[#18181B]"
                }`}
              >
                {domain === "ALL" ? "All domains" : domain}
              </button>
            );
          })}
        </div>

        <input
          type="search"
          aria-label="Search source corpus"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search titles or content..."
          className="w-full sm:w-64 rounded-md border border-[#E2E0D8] bg-white px-3 py-1.5 text-sm text-[#18181B] placeholder:text-[#66666E]"
        />
      </div>

      {/* Corpus List */}
      {loading ? (
        <div className="rounded-lg border border-[#E2E0D8] bg-white p-8 text-center text-sm text-[#52525B]">
          Loading sources...
        </div>
      ) : filtered.length === 0 ? (
        <div className="rounded-lg border border-[#E2E0D8] bg-white p-8 text-center text-sm text-[#52525B]">
          No sources match your search.
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {filtered.map((src) => {
            const isExpanded = expandedId === src.id;
            return (
              <article
                key={src.id}
                className="rounded-lg border border-[#E2E0D8] bg-white p-5 flex flex-col justify-between gap-3"
              >
                <div className="space-y-2">
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="ui-pill font-data text-[11px] font-medium px-2 py-0.5 rounded border border-[#E2E0D8] bg-[#F7F6F2] text-[#18181B]">
                        {src.source_code}
                      </span>
                      <span className="ui-pill text-[11px] px-2 py-0.5 rounded border border-[#E2E0D8] bg-white text-[#52525B]">
                        {src.domain_tag}
                      </span>
                      {src.is_custom ? (
                        <span className="ui-pill font-data text-[10px] px-1.5 py-0.5 rounded border border-[#A5F3FC] bg-[#ECFEFF] text-[#0E7490]">
                          custom
                        </span>
                      ) : null}
                    </div>
                    {src.is_custom ? (
                      confirmDeleteId === src.id ? (
                        <div className="flex items-center gap-1 shrink-0">
                          <button
                            type="button"
                            onClick={() => handleDelete(src.id)}
                            className="ui-pill rounded border border-[#FECDD3] bg-[#FFF1F2] px-2 py-0.5 text-[11px] font-medium text-[#BE123C] hover:bg-[#FFE4E6]"
                          >
                            Confirm
                          </button>
                          <button
                            type="button"
                            onClick={() => setConfirmDeleteId(null)}
                            className="ui-pill rounded border border-[#E2E0D8] bg-white px-2 py-0.5 text-[11px] text-[#52525B] hover:bg-[#F1EFE9]"
                          >
                            Cancel
                          </button>
                        </div>
                      ) : (
                        <button
                          type="button"
                          onClick={() => setConfirmDeleteId(src.id)}
                          aria-label={`Delete source ${src.title}`}
                          className="rounded p-1 text-[#66666E] hover:bg-[#FFF1F2] hover:text-[#BE123C]"
                        >
                          <Trash size={15} aria-hidden="true" />
                        </button>
                      )
                    ) : null}
                  </div>

                  <div className="flex items-start gap-2">
                    <FileText size={16} className="text-[#52525B] mt-1 shrink-0" aria-hidden="true" />
                    <h2 className="font-editorial text-lg font-medium leading-snug text-[#18181B]">
                      {src.title}
                    </h2>
                  </div>

                  <p className="text-sm text-[#52525B] leading-relaxed">
                    {isExpanded ? src.content : `${src.content.slice(0, 220)}...`}
                  </p>
                </div>

                <div className="flex items-center justify-between gap-2 pt-3 border-t border-[#E2E0D8]/70">
                  <span className="font-data text-[11px] text-[#52525B]">
                    {src.published_date} / {src.chunk_count} chunks / {src.token_count} tok
                  </span>
                  <button
                    type="button"
                    onClick={() => setExpandedId(isExpanded ? null : src.id)}
                    className="ui-pill text-xs font-medium text-[#0E7490] hover:underline"
                  >
                    {isExpanded ? "Collapse" : "Read full"}
                    <span className="sr-only"> {src.title}</span>
                  </button>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
