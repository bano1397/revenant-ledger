import { DEFAULT_API_URL, isDemoBuild } from "./env";

/** Build-time variables the warning looks at. */
export interface BuildEnv {
  VITE_API_URL?: string;
  VITE_DEMO_MODE?: string;
}

/**
 * The warning for a production build that would call DEFAULT_API_URL:
 * VITE_API_URL is empty and the build is not a demo build. Null when fine.
 */
export function apiUrlBuildWarning(env: BuildEnv): string | null {
  const hasUrl = (env.VITE_API_URL ?? "").trim() !== "";
  if (hasUrl || isDemoBuild(env.VITE_DEMO_MODE)) return null;
  return (
    `VITE_API_URL is empty, so this production build will call ${DEFAULT_API_URL}. ` +
    "Set VITE_API_URL to the Backend URL (for example the Render URL), or set VITE_DEMO_MODE=true for an offline demo build."
  );
}
