import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./app/App";
import { ErrorBoundary } from "./app/ErrorBoundary";
import { createFirestoreStatusListener } from "./api/firestoreListener";
import { setStatusListener } from "./api/statusListener";
import { createAuthService } from "./app/createAuthService";
import { renderBootError } from "./app/bootError";
import { firestoreConfig } from "./config";
import "./styles/index.css";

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
