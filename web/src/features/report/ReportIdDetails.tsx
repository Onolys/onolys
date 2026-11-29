import { Button, NOTE } from "@onolys/common";
import { useState } from "react";

/** Report ID in a details block with a copy action (an ID is data, not a headline or a button label). */
export function ReportIdDetails({ id }: { id: string }) {
  const [copied, setCopied] = useState(false);
  const copy = () => {
    void navigator.clipboard.writeText(id).then(() => setCopied(true));
  };
  return (
    <details data-report-id="" className={NOTE}>
      <summary className="cursor-pointer">Report details</summary>
      <p className="mt-1 flex flex-wrap items-center gap-2">
        <span>Report ID:</span> <code className="break-all">{id}</code>
        <Button type="button" variant="outline" size="sm" onClick={copy}>
          {copied ? "Copied" : "Copy ID"}
        </Button>
      </p>
    </details>
  );
}
