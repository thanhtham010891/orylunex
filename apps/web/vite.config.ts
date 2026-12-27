/// <reference types="vitest/config" />
import { fileURLToPath } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The production build is written into the Python package, where FastAPI serves it.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: {
    outDir: fileURLToPath(new URL("../server/src/orylunex/static", import.meta.url)),
    emptyOutDir: true,
    // Lists every chunk and what it imports; scripts/web/check/size.mjs reads it. Not served (only assets/ is).
    manifest: true,
    // The licences of the libraries in the build, which ask to be passed on with it: .vite/license.md, in the wheel too.
    license: true,
    rollupOptions: {
      output: {
        // The libraries change less often than the app: a release that changes only app code keeps them cached.
        manualChunks(id) {
          if (/node_modules\/(react|react-dom|scheduler|react-router|@tanstack)\//.test(id)) return "vendor";
        },
      },
    },
  },
  server: {
    port: 5173,
    // /inbox: the server sends Home's old links to Home. The Host stays the browser's, not the server's as Vite's short
    // form has it: the server refuses changes whose Origin is another address.
    proxy: Object.fromEntries(
      ["/api", "/inbox"].map((path) => [path, { target: "http://127.0.0.1:8764", changeOrigin: false }]),
    ),
  },
  test: {
    environment: "jsdom",
    setupFiles: ["src/shared/test/setup.ts"],
    testTimeout: 20_000,
    // Profiles of the heavy screens run with `pnpm run profile` only: they measure, they do not check.
    include: process.env.PROFILE ? ["src/**/*.profile.test.tsx"] : ["src/**/*.test.{ts,tsx}"],
    exclude: process.env.PROFILE ? [] : ["src/**/*.profile.test.tsx"],
    // `pnpm run test:coverage`: the summary is checked against coverage-baseline.json (scripts/web/check/coverage.mjs).
    coverage: {
      provider: "v8",
      include: ["src/**/*.{ts,tsx}"],
      exclude: ["src/**/*.test.{ts,tsx}", "src/**/testing.ts", "src/shared/test/**"],
      reporter: ["text-summary", "html", "json-summary"],
    },
  },
});
