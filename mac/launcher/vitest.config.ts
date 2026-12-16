import { defineConfig } from "vitest/config";

// The setup screens' tests: the reducer with fake event streams (src/setup/fixtures), and the
// screens in happy-dom. No Tauri: the window's invoke/listen are stubbed per test.
export default defineConfig({
  test: {
    include: ["src/**/*.test.ts"],
    environment: "node",
  },
});
