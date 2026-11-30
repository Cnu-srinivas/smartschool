import path from "node:path";

import type { NextConfig } from "next";
import createNextIntlPlugin from "next-intl/plugin";

const withNextIntl = createNextIntlPlugin("./src/i18n/request.ts");

const nextConfig: NextConfig = {
  output: "standalone",
  // Pin tracing to this app (a parent directory may contain another lockfile).
  outputFileTracingRoot: path.resolve(__dirname),
  reactStrictMode: true,
  poweredByHeader: false,
  images: {
    // School logos and uploads are served by the API (signed URLs); rendered with <img>.
    unoptimized: true,
  },
};

export default withNextIntl(nextConfig);
