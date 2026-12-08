import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./index.css";
import { App } from "./app/App";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);

// Service worker (Workbox precache of the shell, fonts, WHO tables and phrase audio): production builds only.
if (import.meta.env.PROD && "serviceWorker" in navigator) {
  void import("workbox-window").then(({ Workbox }) => {
    const wb = new Workbox("/sw.js");
    void wb.register();
  });
}
