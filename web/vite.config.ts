import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

const local = process.env.API_ORIGIN ?? "http://localhost:8080";

export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/api": local } },
  test: { environment: "jsdom", include: ["src/**/*.test.tsx"], setupFiles: "./src/setup-tests.ts" },
});
