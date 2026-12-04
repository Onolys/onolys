import { Component, type ReactNode } from "react";
import { ErrorRecovery } from "@ds";
import { recoveryDetails } from "../api/errors";
import { track } from "./analytics";

/** Outside providers and router: their startup, effect and render failures need recovery too. */
export class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean; error?: unknown }> {
  state: { failed: boolean; error?: unknown } = { failed: false };
  /** Preserve the caught error so the recovery screen can extract safe diagnostic details. */
  static getDerivedStateFromError(error: unknown) { return { failed: true, error }; }
  /** Count the committed recovery without attaching the caught exception. */
  componentDidCatch() { track("app_error", { kind: "render" }); }
  /** Replace the failed subtree with the recovery screen and otherwise display the app. */
  render() {
    return this.state.failed
      ? <main className="mx-auto max-w-2xl p-6"><ErrorRecovery {...recoveryDetails(this.state.error)} /></main>
      : this.props.children;
  }
}
