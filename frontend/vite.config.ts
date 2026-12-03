import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";
import { apiUrlBuildWarning } from "./src/config/buildCheck";

export default defineConfig(({ command, mode }) => {
  if (command === "build" && mode === "production") {
    const warning = apiUrlBuildWarning(loadEnv(mode, process.cwd(), "VITE_"));
    if (warning !== null) console.warn(`\n[revenant-ledger] warning: ${warning}\n`);
  }
  return {
    plugins: [react()],
    server: { port: 3000, strictPort: true },
    preview: { port: 3000, strictPort: true },
  };
});
