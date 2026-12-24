import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router";
import { ApiError } from "../shared/api/http";
import { listenBeforeRouter } from "../shared/lib/popGuard";
import { ErrorBoundary } from "../shared/ui/ErrorBoundary";
import { ToastProvider } from "../shared/ui/Toast";
import { AppRoutes } from "./routes";
import { startLoading } from "./startLoading";
import "./index.css";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 5_000,
      // Client errors (404, 422) will not succeed on retry.
      retry: (count, error) => !(error instanceof ApiError && error.status < 500) && count < 2,
    },
  },
});

const root = document.getElementById("root");
if (!root) throw new Error('index.html has no element with id "root"');

listenBeforeRouter();
startLoading(queryClient, window.location);

createRoot(root).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <BrowserRouter>
          {/* Outside the pages' own boundary (in Layout): an error in the layout itself. */}
          <ErrorBoundary>
            <AppRoutes />
          </ErrorBoundary>
        </BrowserRouter>
      </ToastProvider>
    </QueryClientProvider>
  </StrictMode>,
);
