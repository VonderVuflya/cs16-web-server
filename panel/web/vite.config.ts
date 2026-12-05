import { defineConfig, loadEnv } from "vite"

export default defineConfig(({ mode }) => {
  const { PANEL_API_ORIGIN = "http://localhost:3000" } = loadEnv(mode, ".", "PANEL_")
  return {
    server: {
      proxy: {
        "/api": PANEL_API_ORIGIN,
        "/join": PANEL_API_ORIGIN,
      },
    },
  }
})
