"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { fetchHealth } from "@/lib/api";
import type { HealthInfo } from "@/lib/types";

const NAV_ITEMS = [
  { href: "/", label: "Research" },
  { href: "/citations", label: "Citations" },
  { href: "/sources", label: "Sources" },
];

export function NavBar() {
  const pathname = usePathname();
  const [health, setHealth] = useState<HealthInfo | null>(null);

  useEffect(() => {
    let active = true;
    fetchHealth()
      .then((info) => {
        if (active) setHealth(info);
      })
      .catch(() => {
        if (active) setHealth(null);
      });
    return () => {
      active = false;
    };
  }, []);

  return (
    <header className="no-print sticky top-0 z-30 border-b border-[#E2E0D8] bg-[#F7F6F2]/95 backdrop-blur-sm">
      <div className="w-full max-w-[1380px] mx-auto px-3 sm:px-6 lg:px-8 h-14 flex items-center justify-between gap-2 sm:gap-3">
        <div className="flex items-center gap-2.5 sm:gap-6 min-w-0">
          <Link
            href="/"
            className="flex items-center gap-1.5 sm:gap-2 shrink-0 whitespace-nowrap text-[#18181B] focus-visible:rounded-sm"
            aria-label="scoutgraph home"
          >
            <svg
              width="20"
              height="20"
              viewBox="0 0 24 24"
              fill="none"
              aria-hidden="true"
              className="shrink-0"
            >
              <circle cx="5" cy="12" r="2.2" fill="#18181B" />
              <circle cx="19" cy="6" r="2.2" fill="#0E7490" />
              <circle cx="19" cy="12" r="2.2" fill="#166534" />
              <circle cx="19" cy="18" r="2.2" fill="#B45309" />
              <path
                d="M7.2 12H16.8M7.2 12C11.5 12 12.2 6 16.8 6M7.2 12C11.5 12 12.2 18 16.8 18"
                stroke="#18181B"
                strokeWidth="1.5"
                strokeLinecap="round"
              />
            </svg>
            <span className="font-editorial text-[17px] sm:text-[19px] font-medium tracking-[-0.02em]">
              scoutgraph
            </span>
          </Link>

          <nav aria-label="Primary" className="flex items-center gap-0.5 sm:gap-1 overflow-x-auto scrollbar-warm">
            {NAV_ITEMS.map((item) => {
              const active =
                item.href === "/"
                  ? pathname === "/"
                  : pathname?.startsWith(item.href);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={`ui-pill rounded-md px-2 sm:px-3 py-1.5 text-[13px] sm:text-sm font-medium transition-colors ${
                    active
                      ? "bg-white text-[#18181B] border border-[#E2E0D8]"
                      : "text-[#52525B] border border-transparent hover:text-[#18181B] hover:bg-[#F1EFE9]"
                  }`}
                >
                  {item.label}
                </Link>
              );
            })}
          </nav>
        </div>

        <div className="hidden sm:flex items-center gap-2 shrink-0">
          {health ? (
            <span
              className="ui-pill font-data text-[11px] px-2.5 py-1 rounded border border-[#E2E0D8] bg-white text-[#52525B]"
              title={`LangGraph ${health.langgraph_version}, mode ${health.llm_provider}`}
            >
              {health.storage_backend === "supabase" ? "pgvector" : "sqlite"} / {health.llm_provider}
            </span>
          ) : (
            <span className="ui-pill font-data text-[11px] px-2.5 py-1 rounded border border-[#E2E0D8] bg-white text-[#66666E]">
              connecting
            </span>
          )}
        </div>
      </div>
    </header>
  );
}
