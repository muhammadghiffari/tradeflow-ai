import type { NextConfig } from "next";
import { API_URL } from "./src/lib/api-url";

process.env.NEXT_TELEMETRY_DISABLED = "1"; // private mode: neither the build nor the server reports to anybody

const nextConfig: NextConfig = {
  allowedDevOrigins: ["127.0.0.1", "localhost"],
  poweredByHeader: false,
  // three files of 20 MB and the form; by default Next cuts a proxied body at 10 MB and the upload hangs
  experimental: { proxyClientMaxBodySize: "61mb" },
  rewrites: async () => [{ source: "/api/:path*", destination: `${API_URL}/api/:path*` }],
  // The Content-Security-Policy of the pages is in src/proxy.ts, because it changes with every request.
  headers: async () => [
    {
      source: "/:path*",
      headers: [
        { key: "X-Content-Type-Options", value: "nosniff" },
        { key: "X-Frame-Options", value: "DENY" },
        { key: "Referrer-Policy", value: "same-origin" },
        { key: "Permissions-Policy", value: "camera=(), geolocation=(), microphone=()" },
      ],
    },
  ],
};

export default nextConfig;
