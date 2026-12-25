"use client";

import { api, errorText } from "@/lib/api";
import { useState } from "react";

const INPUT =
  "w-full rounded-lg border border-white/20 bg-slate-900 px-3 py-2 text-sm text-slate-100";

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
    <main className="flex min-h-screen items-center justify-center p-6">
      <form method="post" onSubmit={signIn} className="w-full max-w-sm space-y-5">
        <h1 className="text-2xl font-bold text-slate-100">Sign in to TradeFlow</h1>
        <div className="space-y-1.5">
          <label htmlFor="email" className="text-sm text-slate-300">
            E-mail
          </label>
          <input
            id="email"
            name="email"
            type="email"
            autoComplete="username"
            required
            className={INPUT}
          />
        </div>
        <div className="space-y-1.5">
          <label htmlFor="password" className="text-sm text-slate-300">
            Password
          </label>
          <input
            id="password"
            name="password"
            type="password"
            autoComplete="current-password"
            required
            className={INPUT}
          />
        </div>
        {error && (
          <p role="alert" className="text-sm text-red-300">
            {error}
          </p>
        )}
        <button
          type="submit"
          disabled={busy}
          className="w-full rounded-lg bg-cyan-500 px-4 py-2.5 text-sm font-semibold text-slate-950 disabled:opacity-50"
        >
          {busy ? "Signing in" : "Sign in"}
        </button>
      </form>
    </main>
  );
}
