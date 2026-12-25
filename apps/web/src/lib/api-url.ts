/** Where the web server finds the API. The browser itself only talks to the web address. */
export const API_URL =
  process.env.INTERNAL_API_URL || process.env.NEXT_PUBLIC_API_URL || "http://localhost:8888";
