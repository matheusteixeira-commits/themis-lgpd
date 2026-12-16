import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// O build vai para dentro do pacote Python, servido pela API em "/" (sem CDN, sem Node no usuário).
export default defineConfig({
  plugins: [react()],
  base: "./",
  build: {
    outDir: "../src/themis_lgpd/web/estatico",
    emptyOutDir: true,
    assetsInlineLimit: 0, // fontes e imagens como arquivos, nunca em data: dentro do JS
    sourcemap: false,
  },
  server: { proxy: { "/v1": "http://127.0.0.1:8000", "/saude": "http://127.0.0.1:8000" } },
});
