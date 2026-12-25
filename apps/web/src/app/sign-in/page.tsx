"use client";

import { ErrorMessage } from "@/components/message";
import { api, errorText } from "@/lib/api";
import { useState } from "react";

export default function SignInPage() {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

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
      <p className="text-sm">
        Connected to a CEISA simulator, not to customs. An administrator of your company creates the
        accounts.
      </p>
    </main>
  );
}
