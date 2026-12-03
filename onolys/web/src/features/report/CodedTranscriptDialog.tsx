/**
 * Coded transcript dialog: the shared `Dialog` (modal) with the Utt # | Speaker | Utterance |
 * Code(s) | Why table. `CodedTranscriptProvider` is mounted only by ReportView, which builds the
 * rows once and passes them in; it owns the dialog and exposes `open(n?)` through context so
 * ReportView's button and every UtteranceLink open it.
 */
import type { CSSProperties, ReactNode } from "react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { CodedRow, TurnsState } from "./codedRows";
import { CODE_META, SHORT } from "./codeMeta";
import { Badge, Button, DataTable, Dialog, DialogContent, DialogDescription, DialogTitle, LINK_BTN, NOTE, type Column } from "@ds";
import { CodeChip, PLAIN_CODE } from "./CodeChip";
import { CodedDialogContext } from "./codedDialogContext";
import { CODED_TRANSCRIPT_HIGHLIGHT_MS } from "../../constants";

export interface CodedTranscriptProviderProps {
  turns: TurnsState;
  /** Built once by ReportView (empty until the transcript is ready). */
  rows: readonly CodedRow[];
  /** Number of practitioner utterances in `rows`. */
  practitioner: number;
  /** Distinct code ids for the legend, in report order. */
  legendIds: readonly string[];
  /** Show the "Not coded" legend entry (sample only). */
  showNotCodedLegend?: boolean;
  children: ReactNode;
}

const /** Prefix rationales with short code labels when an utterance has several codes. */ whyText = (r: CodedRow) => r.why.map((w, i) => (r.codes.length > 1 ? `${SHORT[r.codes[i]?.item_id] ?? r.codes[i]?.item_id}: ${w}` : w));
// Below 760px the shared DataTable stacks each row into a block whose cells carry their column name.
const COLUMNS: Column<CodedRow>[] = [
  { key: "n", header: "Utt #", sortable: false, value: (r) => r.n, render: (r) => r.n },
  { key: "speaker", header: "Speaker", sortable: false, value: (r) => r.speaker },
  { key: "text", header: "Utterance", sortable: false, value: (r) => r.text },
  {
    key: "codes", header: "Code(s)", sortable: false, value: (r) => r.codes.map((c) => c.item_id).join(" "),
    render: (r) => r.codes.length > 0 ? (
      <div data-codes="" className="flex flex-wrap gap-1">
        {r.codes.map((c, i) => <CodeChip key={`${c.item_id}-${i}`} id={c.item_id} />)}
      </div>
    ) : r.notCoded ? (
      <Badge variant="outline" data-code="" className={`rounded font-mono text-xs font-semibold ${PLAIN_CODE} text-muted-foreground`}>
        Not coded
      </Badge>
    ) : r.uncoded ? "—" : null,
  },
  { key: "why", header: "Why", sortable: false, value: (r) => whyText(r).join(" "), render: (r) => whyText(r).map((w, i) => <div key={i}>{w}</div>) },
];
const /** Read the browser's reduced-motion setting before scrolling to a cited utterance. */ prefersReducedMotion = () =>
  typeof window.matchMedia === "function" &&
  window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Give evidence links a shared dialog that scrolls to and highlights the cited utterance. */
export function CodedTranscriptProvider({
  turns,
  rows,
  practitioner,
  legendIds,
  showNotCodedLegend,
  children,
}: CodedTranscriptProviderProps) {
  // State, not a ref: the body mounts a render after `isOpen` flips (portal), and the scroll must wait for it.
  const [body, setBody] = useState<HTMLDivElement | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const [isOpen, setIsOpen] = useState(false);
  const [req, setReq] = useState<{ id: number; n?: number } | null>(null);
  const counter = useRef(0);

  const opener = useRef<HTMLElement | null>(null);

  const open = useCallback((n?: number) => {
    if (!document.querySelector("#transcript-dialog")) opener.current = document.activeElement as HTMLElement | null;
    counter.current += 1;
    setIsOpen(true);
    setReq({ id: counter.current, n });
  }, []);

  // Scroll to and highlight the cited row after the render that carries the request.
  useEffect(() => {
    if (!req || !isOpen || !body) return;
    clearTimeout(timer.current);
    body?.querySelectorAll("tr.hl").forEach((r) => r.classList.remove("hl"));
    if (req.n === undefined) {
      body.scrollTo?.({ top: 0 });
      return;
    }
    const row = document.getElementById(`utt-${req.n}`);
    if (!row) return;
    row.scrollIntoView({
      block: "center",
      behavior: prefersReducedMotion() ? "auto" : "smooth",
    });
    row.classList.add("hl");
    timer.current = setTimeout(() => row.classList.remove("hl"), CODED_TRANSCRIPT_HIGHLIGHT_MS);
  }, [req, isOpen, body]);

  useEffect(() => () => clearTimeout(timer.current), []);

  const onOpenChange = (next: boolean) => {
    setIsOpen(next);
    if (!next) {
      clearTimeout(timer.current);
      body?.querySelectorAll("tr.hl").forEach((r) => r.classList.remove("hl"));
    }
  };

  const api = useMemo(() => ({ open }), [open]);

  return (
    <CodedDialogContext.Provider value={api}>
      {children}
      <Dialog open={isOpen} onOpenChange={onOpenChange}>
        <DialogContent
          id="transcript-dialog"
          style={{ "--utterance-highlight-duration": `${CODED_TRANSCRIPT_HIGHLIGHT_MS}ms` } as CSSProperties}
          showCloseButton={false}
          onCloseAutoFocus={(e) => {
            e.preventDefault();
            opener.current?.focus?.();
            opener.current = null;
          }}
          className="flex h-[88vh] max-h-none w-[min(1100px,calc(100vw-3rem))] max-w-none flex-col gap-0 overflow-hidden p-0 text-foreground max-[640px]:h-dvh max-[640px]:w-screen max-[640px]:max-w-none max-[640px]:rounded-none max-[640px]:border-0"
        >
        <div className="flex min-h-0 w-full flex-1 flex-col tabular-nums">
          <div className="flex flex-none items-start justify-between gap-4 border-b border-border bg-background px-5 py-3.5 max-[640px]:px-4 max-[640px]:py-3">
            <div>
              <DialogTitle className="m-0 text-lg font-semibold">Coded transcript</DialogTitle>
              {turns.status === "ready" ? (
                <DialogDescription className="mt-0.5 text-[0.8125rem] text-muted-foreground">
                  {rows.length} utterances, {practitioner} from the
                  practitioner. Each code shows the reason it was given.
                </DialogDescription>
              ) : null}
            </div>
            <Button
              type="button"
              variant="outline"
              size="icon"
              className="border text-2xl leading-none"
              aria-label="Close"
              onClick={() => onOpenChange(false)}
            >
              ×
            </Button>
          </div>
          <div
            className="min-h-0 flex-1 overflow-auto px-5 pb-5 pt-4 max-[640px]:px-4 max-[640px]:pb-4 max-[640px]:pt-3"
            ref={setBody}
          >
            {turns.status === "loading" ? (
              <p className={NOTE}>Loading transcript…</p>
            ) : null}
            {turns.status === "error" ? (
              <p className={NOTE}>
                We couldn't load the transcript.{" "}
                {turns.retry ? (
                  <Button
                    type="button"
                    variant="link"
                    className={`${LINK_BTN} inline h-auto min-h-0 py-0 align-baseline`}
                    onClick={turns.retry}
                  >
                    Try again
                  </Button>
                ) : null}
              </p>
            ) : null}
            {turns.status === "ready" ? (
              <div className="grid gap-4">
                <p className={NOTE}>
                  Each practitioner utterance carries its code and the reason
                  for it. Client utterances are not coded.
                </p>
                <details data-legend="">
                  <summary className="mb-2.5 cursor-pointer text-sm font-semibold">Code legend</summary>
                  <ul className="m-0 grid list-none grid-cols-[repeat(auto-fill,minmax(230px,1fr))] gap-x-5 gap-y-1.5 p-0 text-[0.8125rem] text-muted-foreground">
                    {legendIds.map((id) => (
                      <li key={id} className="flex items-baseline gap-2">
                        <CodeChip id={id} />
                        <b className="font-medium text-foreground">{CODE_META[id]?.label ?? id}</b>
                      </li>
                    ))}
                    <li className="flex items-baseline gap-2">
                      <Badge variant="outline" data-code="" className={`rounded font-mono text-xs font-semibold ${PLAIN_CODE}`}>
                        P / C
                      </Badge>
                      <b className="font-medium text-foreground">P = practitioner, C = client</b>
                    </li>
                    {showNotCodedLegend ? (
                      <li className="flex items-baseline gap-2">
                        <Badge variant="outline" data-code="" className={`rounded font-mono text-xs font-semibold ${PLAIN_CODE} text-muted-foreground`}>
                          Not coded
                        </Badge>
                        <b className="font-medium text-foreground">Not coded</b>
                      </li>
                    ) : null}
                  </ul>
                </details>
                <div className="rounded-md border border-border">
                  <DataTable rows={rows} columns={COLUMNS} rowKey={(r) => r.turn_id} rowId={(r) => `utt-${r.n}`}
                    ariaLabel="Coded transcript" searchThreshold={Infinity} wrapCells stickyHeader />
                </div>
              </div>
            ) : null}
          </div>
        </div>
        </DialogContent>
      </Dialog>
    </CodedDialogContext.Provider>
  );
}
