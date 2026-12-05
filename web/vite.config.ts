import { defineConfig } from "vite";

const proxy = {
  "/api": {
    target: "http://127.0.0.1:8765",
    rewrite: (path: string) => path.replace(/^\/api/, ""),
  },
};

export default defineConfig({
  server: { host: "127.0.0.1", proxy },
  preview: { host: "127.0.0.1", proxy },
});
