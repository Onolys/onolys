/** The optional "Coded span" start and end (mm:ss) on New session. Blank codes the whole session. */
import { Field, Input, NOTE } from "@ds";

export interface CodedSpanFieldsProps {
  start: string;
  end: string;
  onStart: (v: string) => void;
  onEnd: (v: string) => void;
  disabled?: boolean;
  /** Field message: a local blocker or the one for a 422 `invalid_coded_span`. */
  issue?: string;
  /** Longest span in minutes, from the served limits. */
  maxMinutes?: string;
}

/** Collect an optional start and exclusive end in minutes and seconds, with the configured duration limit. */
export function CodedSpanFields({ start, end, onStart, onEnd, disabled, issue, maxMinutes }: CodedSpanFieldsProps) {
  return (
    <fieldset disabled={disabled} className="m-0 grid min-w-0 gap-2 border-0 p-0">
      <legend className="p-0 text-base font-semibold">Coded span (optional)</legend>
      <p className={NOTE}>
        {`Leave blank to code the whole session. To code only part of it, enter a start and an end as minutes and seconds${maxMinutes ? `, up to ${maxMinutes} minutes long` : ""}. The end is not included.`}
      </p>
      <div className="grid grid-cols-2 gap-4">
        <Field label="Span start (mm:ss)">
          {(id) => (
            <Input id={id} type="text" inputMode="text" placeholder="00:00" value={start}
              aria-invalid={issue ? true : undefined} aria-describedby={issue ? "coded-span-issue" : undefined}
              onChange={(e) => onStart(e.target.value)} />
          )}
        </Field>
        <Field label="Span end (mm:ss)">
          {(id) => (
            <Input id={id} type="text" inputMode="text" placeholder="10:00" value={end}
              aria-invalid={issue ? true : undefined} aria-describedby={issue ? "coded-span-issue" : undefined}
              onChange={(e) => onEnd(e.target.value)} />
          )}
        </Field>
      </div>
      {issue ? (
        <span id="coded-span-issue" role="alert" className="text-sm text-destructive">
          {issue}
        </span>
      ) : null}
    </fieldset>
  );
}
