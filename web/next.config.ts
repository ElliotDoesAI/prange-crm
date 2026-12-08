import type { NextConfig } from "next";
const config: NextConfig = {
  async rewrites() {
    const api = process.env.INTERNAL_API_URL?.replace(/\/$/, "");
    return api
      ? [{ source: "/api/v1/:path*", destination: api + "/api/v1/:path*" }]
      : [];
  },
};
export default config;
