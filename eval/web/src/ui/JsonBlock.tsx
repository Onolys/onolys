import "./ui.css";

/** The one selectable, scrollable, read-only JSON block (both dialogs that show JSON use it). Keyboard focusable so it can be scrolled and selected. */
export function JsonBlock({ json, label, testId }: { json: string; label: string; testId?: string }) {
  return <div className="ui-json" data-testid={testId} role="textbox" aria-readonly="true" aria-multiline="true" tabIndex={0} aria-label={label}><pre>{json}</pre></div>;
}
