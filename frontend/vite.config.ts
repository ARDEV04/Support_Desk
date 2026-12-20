import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  define: { __BACKEND__: JSON.stringify("http") },
  server: {
    port: 5173,
    proxy: { "/api": "http://localhost:8000" },
  },
});
