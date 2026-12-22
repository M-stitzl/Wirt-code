import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Ohne diese Freigabe reagiert die Seite unter http://127.0.0.1:3000 im Dev-Modus auf keine Eingabe.
  allowedDevOrigins: ["127.0.0.1"],
  cacheComponents: true,
  partialPrefetching: true,
};

export default nextConfig;
