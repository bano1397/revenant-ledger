import type { Share } from "../api/schemas";

/** The parts of `navigator` the share flow uses. Both are optional (feature detection). */
export interface ShareEnv {
  canShare?: (data: { files: File[] }) => boolean;
  share?: (data: { text: string; files: File[] }) => Promise<void>;
}

export type ShareRoute = "web_share" | "wa_link";

/**
 * How "send on WhatsApp" shares an approved reminder (Requirements 13.14, 13.15).
 * `web_share` only when the Backend gave a proof, its file is ready, and the
 * browser can share that file; otherwise open the Backend's `share_link`.
 * The link itself always comes from the Backend; nothing is built here.
 */
export function decideShare(share: Share, env: ShareEnv, file: File | null): ShareRoute {
  if (share.proof_url === null || file === null) return "wa_link";
  if (env.share === undefined || env.canShare === undefined) return "wa_link";
  return env.canShare({ files: [file] }) === true ? "web_share" : "wa_link";
}

/**
 * A `navigator.share` rejection named `AbortError` means the shopkeeper
 * cancelled: show nothing (Requirement 13.16). Anything else failed and gets
 * the message plus the `share_link` fallback (Requirement 13.17).
 */
export function classifyShareError(e: unknown): "cancelled" | "failed" {
  if (typeof e === "object" && e !== null && "name" in e && e.name === "AbortError") return "cancelled";
  return "failed";
}
