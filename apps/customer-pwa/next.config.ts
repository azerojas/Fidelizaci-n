import path from "node:path";
import type { NextConfig } from "next";

const gateway = process.env.GATEWAY_URL ?? "http://127.0.0.1:8090";

const config: NextConfig = {
  output: "standalone",
  outputFileTracingRoot: path.join(import.meta.dirname, "../.."),
  turbopack: { root: path.join(import.meta.dirname, "../..") },
  transpilePackages: ["@fidelizacion/ui"],
  poweredByHeader: false,
  rewrites: async () => [{ source: "/api/:path*", destination: `${gateway}/:path*` }],
};

export default config;
