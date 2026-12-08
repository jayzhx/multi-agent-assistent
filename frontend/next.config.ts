import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "standalone",
  reactStrictMode: true,
  devIndicators: false,
  experimental: {
    // 方案生成允许等待 210 秒，代理需覆盖前端 225 秒的等待上限。
    proxyTimeout: 240000,
    middlewareClientMaxBodySize: 20 * 1024 * 1024,
  },
  async rewrites() {
    const apiInternalUrl = process.env.API_INTERNAL_URL ?? "http://localhost:8001";

    return [
      {
        source: "/_AMapService/:path*",
        destination: `${apiInternalUrl}/_AMapService/:path*`,
      },
      {
        source: "/api/:path*",
        destination: `${apiInternalUrl}/:path*`,
      },
    ];
  },
};

export default nextConfig;
