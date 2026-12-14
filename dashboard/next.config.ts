import type { NextConfig } from "next";

// Static export: `npm run build` writes ./out, which geokit serves at http://127.0.0.1:8000
const nextConfig: NextConfig = {
  output: "export",
  trailingSlash: false,
  images: { unoptimized: true },
  turbopack: {
    rules: {
      "*.css": { loaders: ["@tailwindcss/turbopack"], as: "*.css" },
    },
  },
};

export default nextConfig;
