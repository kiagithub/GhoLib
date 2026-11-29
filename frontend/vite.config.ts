import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  base: "/app/",
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: {
      "/api": "http://localhost:8083",
      "/kindle": "http://localhost:8083",
      "/cover": "http://localhost:8083",
      "/movies": "http://localhost:8083",
      "/books": "http://localhost:8083",
      "/download": "http://localhost:8083",
      "/read": "http://localhost:8083",
    },
  },
});
