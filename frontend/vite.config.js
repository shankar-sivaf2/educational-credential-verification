import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Settings shared by "npm run dev" and "npm run preview".
// host: true      -> listen on the network, so a phone on the same Wi-Fi can open the site
// allowedHosts    -> accept any host name, e.g. a Cloudflare tunnel address (Vite refuses
//                    unknown host names otherwise: "Blocked request. This host is not allowed")
// The /api proxy means ONE tunnel or ONE address for port 5173 serves both site and API.
const shared = {
  host: true,
  port: 5173,
  allowedHosts: true,
  proxy: {
    "/api": { target: "http://127.0.0.1:8000", changeOrigin: true },
  },
};

export default defineConfig({
  plugins: [react()],
  server: shared,
  preview: { ...shared, port: 4173 },
});
