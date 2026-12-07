import React from "react";
import { createRoot } from "react-dom/client";

// The episode flow is the main screen; the previous screens stay reachable from advanced settings (?legacy=1).
const legacy = new URLSearchParams(window.location.search).has("legacy");
const load = legacy
  ? Promise.all([import("./AionApp"), import("./aion.css")]).then(([m]) => m.default)
  : import("./episode/EpisodeApp").then((m) => m.default);   // it brings its own styles, in the order they must apply
load.then((App) =>
  createRoot(document.getElementById("root")!).render(
    <React.StrictMode>
      <App />
    </React.StrictMode>,
  ),
);
