import { defineConfig } from "@playwright/test";

const baseURL = process.env.CAMS_TEST_URL || "http://127.0.0.1:5197";
export default defineConfig({
  testDir: "./tests",
  use: { baseURL, channel: process.env.CAMS_BROWSER },
  webServer: process.env.CAMS_TEST_URL ? undefined : {
    command: "npm run dev -- --host 127.0.0.1 --port 5197",
    url: baseURL,
  },
});
