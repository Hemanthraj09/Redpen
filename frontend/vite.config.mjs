import { defineConfig } from "vite";
import tailwindcss from "tailwindcss";

export default defineConfig({
  css: {
    postcss: {
      plugins: [
        tailwindcss({
          content: ["./index.html", "./src/**/*.{ts,tsx}"],
          theme: {
            extend: {
              colors: {
                paper: "#FBF7EF",
                ink: "#1F2430",
                redpen: "#D7263D",
                graphite: "#6B7280",
                tick: "#3E7C59",
                rule: "#E7E0D2",
              },
              fontFamily: {
                serif: ['"Newsreader"', "Georgia", "serif"],
                sans: ['"IBM Plex Sans"', "system-ui", "sans-serif"],
                mono: ['"IBM Plex Mono"', "ui-monospace", "monospace"],
                hand: ['"Caveat"', "cursive"],
              },
            },
          },
        }),
      ],
    },
  },
  server: {
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
});
