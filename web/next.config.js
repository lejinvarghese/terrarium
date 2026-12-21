/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: false, // Required for Arwes
  images: {
    domains: ["localhost", "mutatedterrarium.com"],
  },
  experimental: {
    optimizePackageImports: ["@arwes/react"],
    serverComponentsExternalPackages: ["better-sqlite3"],
  },
  // Retired URLs keep working: /incubator is the synths' dashboard at
  // /landscapes/undergrowth, /undergrowth is replaced by the landscapes index
  async redirects() {
    return [
      {
        source: "/incubator",
        destination: "/landscapes/undergrowth",
        permanent: false,
      },
      {
        // The scheduler page became the Engine tab of the Canopy
        source: "/scheduler",
        destination: "/landscapes/canopy?tab=engine",
        permanent: false,
      },
      {
        // Jarvis is a cell of the Canopy now, behind the same login
        source: "/jarvis",
        destination: "/landscapes/canopy",
        permanent: false,
      },
      {
        source: "/undergrowth",
        destination: "/landscapes",
        permanent: false,
      },
    ];
  },
  // Allow Cloudflare tunnel domain in development
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "Access-Control-Allow-Origin", value: "*" },
          {
            key: "Access-Control-Allow-Methods",
            value: "GET,POST,PUT,DELETE,OPTIONS",
          },
          { key: "Access-Control-Allow-Headers", value: "Content-Type" },
        ],
      },
    ];
  },
};

module.exports = nextConfig;
