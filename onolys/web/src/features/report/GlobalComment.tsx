import { Fragment } from "react";
import type { GlobalEntry } from "../../api/report";
import type { components } from "../../api/schema";
import { evidenceUtterances } from "./codedRows";
import { UtteranceLink } from "./UtteranceLink";

type Turn = components["schemas"]["TranscriptTurn"];

/** Show the rating rationale alongside links to its cited utterances when the transcript is available. */
export function GlobalComment({ global, turns }: { global: GlobalEntry; turns: readonly Turn[] | null }) {
  const evidence = turns ? evidenceUtterances(global, turns) : [];
  return (
    <>
      {global.onolys.reason}
      {evidence.map((n) => (
        <Fragment key={n}>{" "}<UtteranceLink n={n} bracketed /></Fragment>
      ))}
    </>
  );
}
