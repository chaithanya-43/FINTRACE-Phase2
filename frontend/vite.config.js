import { defineConfig } from "vite";

const proxy = { "/api": `http://127.0.0.1:${process.env.PHASE2_API_PORT || 8011}` };

export default defineConfig({
  server: { host: "127.0.0.1", port: 5181, strictPort: true, proxy },
  preview: { host: "127.0.0.1", port: 5181, strictPort: true, proxy },
});
