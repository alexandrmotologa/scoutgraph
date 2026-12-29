import type { Metadata } from "next";
import { Inter, JetBrains_Mono, Newsreader } from "next/font/google";
import "./globals.css";
import { ErrorBoundary } from "@/components/ErrorBoundary";
import { NavBar } from "@/components/NavBar";

const inter = Inter({
  subsets: ["latin"],
  weight: ["400", "500", "600"],
  variable: "--font-inter",
  display: "swap",
});

const newsreader = Newsreader({
  subsets: ["latin"],
  weight: ["400", "500", "600"],
  style: ["normal", "italic"],
  variable: "--font-newsreader",
  display: "swap",
});

const jetbrainsMono = JetBrains_Mono({
  subsets: ["latin"],
  weight: ["400", "500"],
  variable: "--font-jetbrains-mono",
  display: "swap",
});

export const metadata: Metadata = {
  metadataBase: new URL("https://scoutgraph-henna.vercel.app"),
  title: "scoutgraph | Parallel Deep-Research Workbench",
  description:
    "Parallel multi-agent deep research harness with LangGraph Send() fan-out, context quarantine accounting, mid-flight steering, and claim-to-source verification.",
  openGraph: {
    title: "scoutgraph | Parallel Deep-Research Workbench",
    description:
      "Parallel LangGraph Send() deep-research harness with context quarantine, mid-flight branch steering, claim pruning, and interactive citation graph.",
    type: "website",
    siteName: "scoutgraph",
  },
  twitter: {
    card: "summary",
    title: "scoutgraph | Parallel Deep-Research Workbench",
    description:
      "Parallel LangGraph Send() deep-research harness with context quarantine accounting and claim-to-source verification.",
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="en"
      className={`${inter.variable} ${newsreader.variable} ${jetbrainsMono.variable}`}
    >
      <body className="min-h-screen flex flex-col">
        <NavBar />
        <main className="flex-1 w-full max-w-[1380px] mx-auto px-4 sm:px-6 lg:px-8 py-6">
          <ErrorBoundary>{children}</ErrorBoundary>
        </main>
      </body>
    </html>
  );
}
