/**
 * Decorative ghost and lantern art for the Error_Screen (Requirement 3.28).
 * The image carries no information beyond the text: empty `alt`,
 * `aria-hidden`, and no pointer events (Requirement 5.15).
 */
export type ErrorArtKind = "ghost" | "lantern";

const GHOST_SVG =
  '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">' +
  '<path d="M32 6c-11 0-20 9-20 20v30l6-5 5 5 5-5 4 5 4-5 5 5 5-5 6 5V26C52 15 43 6 32 6z" fill="#f7f0de" opacity=".9"/>' +
  '<circle cx="25" cy="27" r="3.5" fill="#14110e"/><circle cx="39" cy="27" r="3.5" fill="#14110e"/>' +
  '<ellipse cx="32" cy="38" rx="4" ry="5" fill="#14110e"/></svg>';

const LANTERN_SVG =
  '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">' +
  '<circle cx="32" cy="36" r="24" fill="#f5b941" opacity=".18"/>' +
  '<path d="M26 8h12M32 8v6" stroke="#e2d3ad" stroke-width="3" stroke-linecap="round"/>' +
  '<rect x="22" y="14" width="20" height="6" rx="2" fill="#4a4036"/>' +
  '<path d="M23 20h18l3 26H20z" fill="#fcd34d" opacity=".85"/>' +
  '<ellipse cx="32" cy="34" rx="4" ry="7" fill="#fde7a8"/>' +
  '<rect x="18" y="46" width="28" height="6" rx="2" fill="#4a4036"/></svg>';

export const ART_SRC: Record<ErrorArtKind, string> = {
  ghost: `data:image/svg+xml,${encodeURIComponent(GHOST_SVG)}`,
  lantern: `data:image/svg+xml,${encodeURIComponent(LANTERN_SVG)}`,
};

export function ErrorArt({ kind }: { kind: ErrorArtKind }) {
  return (
    <img
      src={ART_SRC[kind]}
      alt=""
      aria-hidden="true"
      width={96}
      height={96}
      data-art={kind}
      className="pointer-events-none select-none motion-safe:animate-pulse"
    />
  );
}
