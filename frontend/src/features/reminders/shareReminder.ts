import type { Share } from "../../api/schemas";
import type { ShareEnv } from "../../lib/shareDecision";

/**
 * The browser's own share sheet, feature-detected. Methods are bound to
 * `navigator` because calling them detached throws "Illegal invocation".
 */
export function browserShareEnv(): ShareEnv {
  if (typeof navigator === "undefined") return {};
  const nav = navigator as Navigator & Partial<Pick<Navigator, "canShare" | "share">>;
  return {
    canShare: typeof nav.canShare === "function" ? (d) => nav.canShare(d) : undefined,
    share: typeof nav.share === "function" ? (d) => nav.share(d) : undefined,
  };
}

/** True when the browser might share files at all (both methods exist). */
export function mayShareFiles(env: ShareEnv): boolean {
  return env.share !== undefined && env.canShare !== undefined;
}

/** The proof as a `File` named and typed by the Backend Share_Object. */
export function proofFile(blob: Blob, share: Share): File {
  return new File([blob], share.proof_filename ?? "proof.png", {
    type: share.proof_content_type ?? (blob.type || "image/png"),
  });
}

/**
 * Opens the Backend `share_link` in a new browsing context with no opener
 * and no referrer (Requirements 13.15, 16.11). Must be called synchronously
 * inside the tap so the browser treats it as user-initiated. The link is
 * never built here.
 */
export function openShareLink(link: string): void {
  window.open(link, "_blank", "noopener,noreferrer");
}

/**
 * Saves `blob` as `filename` through a temporary object URL that is revoked
 * right after the download starts (Requirement 16.6).
 */
export function downloadBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  try {
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.rel = "noopener";
    a.style.display = "none";
    document.body.appendChild(a);
    a.click();
    a.remove();
  } finally {
    URL.revokeObjectURL(url);
  }
}
