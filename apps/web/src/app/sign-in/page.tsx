"use client";

import { ErrorMessage } from "@/components/message";
import { api, errorText } from "@/lib/api";
import { useState } from "react";

const DEMO = process.env.NEXT_PUBLIC_DEMO === "1"; // the public demo; written in at build time

export default function SignInPage() {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const startDemo = async () => {
    setBusy(true);
    setError("");
    try {
      await api("/auth/demo", "POST");
      window.location.assign("/upload");
    } catch (reason) {
      setError(errorText(reason));
      setBusy(false);
    }
  };

  const signIn = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      await api("/auth/sign-in", "POST", {
        email: form.get("email"),
        password: form.get("password"),
      });
      window.location.assign("/batches"); // a full load, so nothing of an earlier user stays in memory
    } catch (reason) {
      setError(errorText(reason));
      setBusy(false);
    }
  };

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col justify-center gap-6 p-4">
      <title>Sign in - TradeFlow</title>
      <div className="space-y-2">
        <p className="text-4xl font-extrabold text-stamp [font-stretch:75%]">TradeFlow</p>
        <p>
          Check a bill of lading, a packing list and an invoice, then submit the import declaration.
        </p>
      </div>
      {DEMO ? (
        <section className="sheet space-y-4 p-6">
          <h1 className="!text-2xl">Try the demo</h1>
          <p>
            You get an empty company of your own and fictional documents to send. Do not upload real
            documents: this is a public demo, and its data disappears when nobody uses it for a
            while.
          </p>
          <p className="text-sm">
            No model runs here. The answers for the sample documents were recorded; every other file
            is left for a person to type.
          </p>
          <ErrorMessage>{error}</ErrorMessage>
          <button
            type="button"
            onClick={startDemo}
            disabled={busy}
            className="btn btn-primary w-full"
          >
            {busy ? "Starting" : "Start the demo"}
          </button>
        </section>
      ) : (
        <form method="post" onSubmit={signIn} className="sheet space-y-5 p-6">
          <h1 className="!text-2xl">Sign in</h1>
          <div className="space-y-1">
            <label htmlFor="email" className="font-semibold">
              E-mail
            </label>
            <input
              id="email"
              name="email"
              type="email"
              autoComplete="username"
              required
              className="input"
            />
          </div>
          <div className="space-y-1">
            <label htmlFor="password" className="font-semibold">
              Password
            </label>
            <input
              id="password"
              name="password"
              type="password"
              autoComplete="current-password"
              required
              className="input"
            />
          </div>
          <ErrorMessage>{error}</ErrorMessage>
          <button type="submit" disabled={busy} className="btn btn-primary w-full">
            {busy ? "Signing in" : "Sign in"}
          </button>
        </form>
      )}
      <p className="text-sm">
        Connected to a CEISA simulator, not to customs.
        {!DEMO && " An administrator of your company creates the accounts."}
      </p>
    </main>
  );
}
