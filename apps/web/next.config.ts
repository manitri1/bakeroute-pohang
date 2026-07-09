import type { NextConfig } from "next";

// @SPEC:WEB-001-R2 — proxy browser requests to the FastAPI backend so that
// CORSMiddleware is never required on apps/api (backend stays unmodified).
const nextConfig: NextConfig = {
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination: "http://localhost:8001/api/:path*",
      },
    ];
  },
};

export default nextConfig;
