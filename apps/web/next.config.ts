import type { NextConfig } from "next";

// Next.js 16: Turbopack is the default bundler — no --turbopack flag needed.
// Cache Components (replaces PPR) can be enabled via: cacheComponents: true
const API_URL =
  process.env.INTERNAL_API_URL || process.env.NEXT_PUBLIC_API_URL || "http://localhost:8888";

const nextConfig: NextConfig = {
  // turbopack: {}, // top-level in Next.js 16 (was experimental.turbopack in v15)
  allowedDevOrigins: ["127.0.0.1", "localhost"],
  // three files of 20 MB and the form; by default Next cuts a proxied body at 10 MB and the upload hangs
  experimental: { proxyClientMaxBodySize: "61mb" },
  rewrites: async () => ({
    beforeFiles: [],
    afterFiles: [],
    // fallback: the web app's own /api/auth routes come first until Task 7 removes them
    fallback: [{ source: "/api/:path*", destination: `${API_URL}/api/:path*` }],
  }),
};

export default nextConfig;
