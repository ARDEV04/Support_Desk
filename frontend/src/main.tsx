import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { HashRouter, MemoryRouter } from "react-router-dom";

declare const __BACKEND__: "http" | "live";
// The hosted page only syncs plain #names, so live mode keeps its routes in memory.
const Router = __BACKEND__ === "live" ? MemoryRouter : HashRouter;
import App from "./App";
import { UIProvider } from "./ui";
import "./styles.css";

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: false, staleTime: 5_000, refetchOnWindowFocus: true } },
});

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <UIProvider>
        <Router>
          <App />
        </Router>
      </UIProvider>
    </QueryClientProvider>
  </StrictMode>,
);
