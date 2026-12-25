import type { NextConfig } from "next";
import { API_URL } from "./src/lib/api-url";

// Next.js 16: Turbopack is the default bundler — no --turbopack flag needed.
// Cache Components (replaces PPR) can be enabled via: cacheComponents: true

const nextConfig: NextConfig = {
  // turbopack: {}, // top-level in Next.js 16 (was experimental.turbopack in v15)
  allowedDevOrigins: ["127.0.0.1", "localhost"],
  // three files of 20 MB and the form; by default Next cuts a proxied body at 10 MB and the upload hangs
  experimental: { proxyClientMaxBodySize: "61mb" },
  rewrites: async () => [{ source: "/api/:path*", destination: `${API_URL}/api/:path*` }],
};

export default nextConfig;
