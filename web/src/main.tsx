import React from "react";
import { createRoot } from "react-dom/client";
import App from "./AionApp";
import "./aion.css";
createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
