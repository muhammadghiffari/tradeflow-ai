"use client";

export default function ErrorPage({ reset }: { reset: () => void }) {
  return (
    <main className="mx-auto max-w-xl space-y-4 p-8">
      <title>Error - TradeFlow</title>
      <h1>This page could not be opened</h1>
      <p role="alert">
        The TradeFlow server gave no answer. Check that the API is running, then try again.
      </p>
      <button type="button" className="btn" onClick={reset}>
        Try again
      </button>
    </main>
  );
}
