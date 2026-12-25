"use client";

import { api, errorText } from "@/lib/api";
import type { System, User } from "@/lib/session";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";

const READ_BY: Record<System["provider"], string> = {
  stub: "Demo mode: only the fictional sample documents can be read, from recorded answers.",
  gemini: "Documents are sent to Google Gemini to be read.",
  olmocr: "Documents are sent to the olmOCR server in the settings to be read.",
  ollama: "Documents are read by Ollama.",
};

export function Header({ user, system }: { user: User; system: System }) {
  const pathname = usePathname();
  const [error, setError] = useState("");
  const links = [
    { href: "/batches", label: "Declarations" },
    { href: "/upload", label: "Upload" },
    { href: "/audit", label: "History" },
    ...(user.role === "admin" ? [{ href: "/users", label: "Add user" }] : []),
  ];

  const signOut = async () => {
    try {
      await api("/auth/sign-out", "POST");
      window.location.assign("/sign-in"); // a full load, so nothing of this user stays in memory
    } catch (reason) {
      setError(`You are still signed in. ${errorText(reason)}`);
    }
  };

  return (
    <header>
      <a
        href="#main"
        className="btn sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50"
      >
        Skip to the content
      </a>
      <div className="flex flex-wrap items-center gap-x-6 gap-y-1 bg-white px-4 py-2 lg:px-6">
        <span className="text-xl font-extrabold text-stamp [font-stretch:75%]">TradeFlow</span>
        <nav aria-label="Main" className="order-last flex w-full gap-1 sm:order-none sm:w-auto">
          {links.map(({ href, label }) => {
            const here = pathname.startsWith(href);
            return (
              <Link
                key={href}
                href={href}
                aria-current={here ? "page" : undefined}
                className={`plain border-b-[3px] px-2 py-1 text-sm font-semibold hover:border-stamp ${here ? "border-stamp text-stamp" : "border-transparent"}`}
              >
                {label}
              </Link>
            );
          })}
        </nav>
        <span className="ml-auto min-w-0 truncate text-sm text-ink-soft">{user.email}</span>
        <button type="button" onClick={signOut} className="btn">
          Sign out
        </button>
        {error && (
          <p role="alert" className="w-full text-sm text-bad">
            {error}
          </p>
        )}
      </div>
      <p className="bg-ink px-4 py-1.5 text-sm text-white lg:px-6">
        <strong>Connected to a CEISA simulator, not to customs.</strong>{" "}
        {system.private && (
          <strong>Private mode: nothing leaves the computer that runs TradeFlow. </strong>
        )}
        {READ_BY[system.provider]}
      </p>
    </header>
  );
}
