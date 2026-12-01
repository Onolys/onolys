import { CopyButton, NOTE } from "@ds";

/** Report ID in a details block with a copy action (an ID is data, not a headline or a button label). */
export function ReportIdDetails({ id }: { id: string }) {
  return (
    <details data-report-id="" className={NOTE}>
      <summary className="cursor-pointer">Report details</summary>
      <p className="mt-1 flex flex-wrap items-center gap-2">
        <span>Report ID:</span> <code className="break-all">{id}</code>
        <CopyButton key={id} value={id} label="Copy ID" feedback="persistent" showIcon={false} />
      </p>
    </details>
  );
}
