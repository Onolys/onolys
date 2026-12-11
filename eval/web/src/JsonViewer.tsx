import type { ReactNode, RefObject } from 'react';
import { Button, CopyButton, Disclosure } from '@ds';
import { AppDialog } from './ui/AppDialog';
import { JsonBlock } from './ui/JsonBlock';

/** Pretty-printed text for any JSON value (JSON.stringify returns undefined for functions and undefined). */
export const /** Indent saved JSON by two spaces and use an empty string when serialization yields undefined. */ prettyJson = (value: unknown) => JSON.stringify(value, null, 2) ?? '';

type JsonDialogProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: string;
  /** Extra content between the header and the JSON (e.g. a copyable id). */
  extra?: ReactNode;
  /** Formatted view of the value. When set, the raw JSON moves into a secondary disclosure. */
  summary?: ReactNode;
  /** The JSON value to show. Ignored while `loading` or `error` is set. */
  value?: unknown;
  loading?: boolean;
  error?: string;
  onRetry?: () => void;
  retryPending?: boolean;
  /** Element to focus when the dialog closes (for a trigger that is not a Radix trigger). */
  returnFocus?: RefObject<HTMLElement | null>;
};

/** A modal for saved JSON with a wrapped, scrollable code block and a copy action. */
export function JsonDialog({ open, onOpenChange, title, description, extra, summary, value, loading, error, onRetry, retryPending, returnFocus }: JsonDialogProps) {
  const json = loading || error ? '' : prettyJson(value);
  return <AppDialog open={open} onOpenChange={onOpenChange} title={title} wide returnFocus={returnFocus}
    description={description ?? 'Pretty-printed JSON. Scroll to read it, or copy it.'}
    footer={<CopyButton value={json} disabled={!json} feedback="status" size="default" showIcon={false}
      failureMessage="Could not copy. Select the JSON to copy it manually." />}>
    {extra}
    {error ? <div role="alert" className="grid gap-2"><p>{error}</p>{onRetry && <div><Button type="button" pending={retryPending} onClick={onRetry}>Retry JSON</Button></div>}</div>
      : loading ? <p role="status">Loading JSON…</p>
        : summary ? <>{summary}<Disclosure label="Raw JSON"><JsonBlock json={json} label={`${title} (JSON)`} testId="json-scroll" /></Disclosure></>
          : <JsonBlock json={json} label={`${title} (JSON)`} testId="json-scroll" />}
  </AppDialog>;
}
