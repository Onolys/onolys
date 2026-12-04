import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./app/App";
import { ErrorBoundary } from "./app/ErrorBoundary";
import { createFirestoreStatusListener } from "./api/firestoreListener";
import { setStatusListener } from "./api/statusListener";
import { createAuthService } from "./app/createAuthService";
import { renderBootError } from "./app/bootError";
import { initAnalytics } from "./app/analytics";
import { firestoreConfig } from "./config";
import "./app/index.css";

initAnalytics();
setStatusListener(createFirestoreStatusListener(firestoreConfig()));

void createAuthService()
  .then((authService) => {
    createRoot(document.getElementById("root")!).render(
      <StrictMode>
        <ErrorBoundary><App authService={authService} /></ErrorBoundary>
      </StrictMode>,
    );
  })
  .catch((err: unknown) => {
    console.error("Boot failed", err);
    renderBootError(document.getElementById("root")!);
  });
