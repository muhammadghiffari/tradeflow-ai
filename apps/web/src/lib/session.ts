import { cookies } from "next/headers";
import { API_URL } from "./api-url";

export interface User {
  email: string;
  role: "operator" | "admin";
}

export interface System {
  provider: "stub" | "gemini" | "ollama" | "olmocr";
  private: boolean;
}

const COOKIE = "tradeflow_session";

/** Ask the API as the signed-in person; null without a session. */
async function ask<T>(path: string): Promise<T | null> {
  const token = (await cookies()).get(COOKIE)?.value;
  if (!token) return null;
  const res = await fetch(`${API_URL}/api${path}`, {
    headers: { cookie: `${COOKIE}=${token}` },
    cache: "no-store",
  });
  if (res.status === 401) return null;
  if (!res.ok) throw new Error(`The API answered ${res.status}.`);
  return res.json();
}

/** The API checks every request itself; this only decides which page to show. */
export const getUser = () => ask<User>("/auth/me");
export const getSystem = () => ask<System>("/system");
