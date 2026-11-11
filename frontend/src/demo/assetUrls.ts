/**
 * Bundled Demo_Fixture assets (page photo, line crops, proof image), keyed
 * by file name. Vite resolves each file to a URL at build time, so a file
 * that is missing from `assets/` is simply absent from this map.
 */
const modules = import.meta.glob<string>("./assets/*.png", {
  eager: true,
  query: "?url",
  import: "default",
});

export const DEMO_ASSET_URLS: Readonly<Record<string, string>> = Object.freeze(
  Object.fromEntries(
    Object.entries(modules).map(([path, url]) => [path.slice("./assets/".length), url]),
  ),
);
