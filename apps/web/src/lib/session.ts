import { cookies } from "next/headers";
import { API_URL } from "./api-url";

export interface User {
  email: string;
  role: string;
}

const COOKIE = "tradeflow_session";

/** The signed-in user, or null. The API checks every request itself; this only decides which page to show. */
export async function getUser(): Promise<User | null> {
  const token = (await cookies()).get(COOKIE)?.value;
  if (!token) return null;
  const res = await fetch(`${API_URL}/api/auth/me`, {
    headers: { cookie: `${COOKIE}=${token}` },
    cache: "no-store",
  });
  if (res.status === 401) return null;
  if (!res.ok) throw new Error(`The API answered ${res.status}.`);
  return res.json();
}
