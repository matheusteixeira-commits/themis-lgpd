import { CSPProvider } from "@base-ui/react/csp-provider";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import "./estilo.css";

// Ações de teclado não animam (ver estilo.css): o atributo data-teclado marca que o último gesto veio
// do teclado, e o primeiro toque ou clique o retira. Nada é registrado; só o atributo muda.
const raiz = document.documentElement;
addEventListener("keydown", (e) => {
  if (!e.metaKey && !e.altKey) raiz.setAttribute("data-teclado", "");
}, { capture: true });
addEventListener("pointerdown", () => raiz.removeAttribute("data-teclado"), { capture: true });

// A CSP da interface não aceita <style> injetado: os componentes do Base UI usam só o CSS deste pacote.
createRoot(document.getElementById("raiz")!).render(
  <StrictMode>
    <CSPProvider disableStyleElements>
      <App />
    </CSPProvider>
  </StrictMode>,
);
