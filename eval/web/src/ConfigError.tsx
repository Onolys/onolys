/** Shown instead of the app when the build settings (API origin, Firebase keys) are missing or invalid. */
export function ConfigError({ error }: { error: unknown }) {
  const detail = error instanceof Error ? error.message : String(error);
  return <div className="app-message" role="alert">
    <h2>Configuration error</h2>
    <p>This build of eval is missing a valid setting. Tell the Onolys team.</p>
    <p><code>{detail}</code></p>
  </div>;
}
