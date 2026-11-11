import { render } from "@testing-library/react";
import { App } from "../../src/App";

/** Opens the whole app (all providers, shell and router) at `path`. */
export function openAt(path: string) {
  window.history.pushState({}, "", path);
  return render(<App />);
}
