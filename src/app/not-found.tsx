import Link from "next/link";

export default function NotFound() {
  return (
    <div className="mx-auto max-w-lg rounded-lg border border-[#E2E0D8] bg-white p-8 text-center space-y-3 my-10">
      <p className="font-data text-xs text-[#52525B]">404</p>
      <h1 className="font-editorial text-3xl font-medium tracking-[-0.02em] text-[#18181B]">
        Page not found
      </h1>
      <p className="text-sm text-[#52525B] leading-relaxed">
        The requested route does not exist in scoutgraph. Return to the research
        desk to run or inspect saved briefs.
      </p>
      <div className="pt-2">
        <Link
          href="/"
          className="ui-pill inline-block rounded-md bg-[#18181B] px-4 py-2 text-sm font-medium text-white hover:bg-[#27272A]"
        >
          Back to research desk
        </Link>
      </div>
    </div>
  );
}
