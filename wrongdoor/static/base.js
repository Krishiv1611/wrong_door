// Where this copy of Wrong Door is served from: "" at the root, or a prefix such as /wrong_door/live
// (the in-browser demo on GitHub Pages). Every app path in browser code goes through appUrl().
export const BASE = new URL("..", import.meta.url).pathname.replace(/\/$/, "");

export function appUrl(path) {
  return path.startsWith("/") ? BASE + path : path;
}
