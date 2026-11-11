import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import "./styles/index.css";

const container = document.getElementById("root");
if (container === null) {
  throw new Error("Root element #root not found");
}

// React's default error hooks print to the console; the app logs nothing (Requirement 16.7).
const silent = () => undefined;

createRoot(container, {
  onCaughtError: silent,
  onUncaughtError: silent,
  onRecoverableError: silent,
}).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
