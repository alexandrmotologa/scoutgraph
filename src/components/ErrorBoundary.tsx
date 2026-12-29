"use client";

import React from "react";

interface State {
  hasError: boolean;
}

export class ErrorBoundary extends React.Component<
  { children: React.ReactNode },
  State
> {
  constructor(props: { children: React.ReactNode }) {
    super(props);
    this.state = { hasError: false };
  }

  static getDerivedStateFromError(): State {
    return { hasError: true };
  }

  componentDidCatch(error: Error): void {
    console.error("UI error boundary caught:", error.message);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div
          role="alert"
          className="rounded-lg border border-[#FECDD3] bg-[#FFF1F2] p-6 text-[#18181B]"
        >
          <h2 className="font-editorial text-xl font-medium">
            Interface error encountered
          </h2>
          <p className="mt-2 text-sm text-[#52525B]">
            Something went wrong while rendering this view. Reload the page to
            continue with your saved research runs.
          </p>
          <button
            type="button"
            onClick={() => this.setState({ hasError: false })}
            className="mt-4 ui-pill rounded-md border border-[#E2E0D8] bg-white px-4 py-2 text-sm font-medium text-[#18181B] hover:bg-[#F1EFE9]"
          >
            Try again
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}
