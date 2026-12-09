import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";

import App from "./App";
import { applyStoredTheme } from "./components/ThemePicker";
import "./theme.css";
import "./styles.css";

// Set the theme before the first paint, so the page does not flash the
// default palette and then correct itself.
applyStoredTheme();

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </React.StrictMode>,
);
