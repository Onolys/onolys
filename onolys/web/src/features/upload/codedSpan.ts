/**
 * The optional coded span on New session: start and end as mm:ss, sent as `coded_span` in milliseconds
 * (half-open: the end is not included). Blank means the whole session. The length limit comes from the
 * served upload limits; the word limit can only be checked by the server once it has the transcript.
 */
import type { ApiError } from "@/api/errors";
import { ErrorCode, hasErrorCode } from "@/api/errorCodes";
import { formatMinutes } from "@/api/uploadLimits";
import type { UploadLimits } from "@/api/types";

export interface CodedSpan {
  start_ms: number;
  end_ms: number;
}

const CLOCK = /^(\d{1,4}):([0-5]\d)$/;
const MS_PER_S = 1000;

/** "mm:ss" to milliseconds; undefined when it is not a clock time. */
export function parseClock(text: string): number | undefined {
  const m = CLOCK.exec(text.trim());
  return m ? (Number(m[1]) * 60 + Number(m[2])) * MS_PER_S : undefined;
}

/** Local blocker for the span fields, or undefined when blank (whole session) or fine. */
export function codedSpanIssue(start: string, end: string, limits?: UploadLimits): string | undefined {
  const s = start.trim();
  const e = end.trim();
  if (s === "" && e === "") return undefined;
  if (s === "" || e === "") return "Enter both a start and an end, or leave both blank to code the whole session.";
  const from = parseClock(s);
  const to = parseClock(e);
  if (from === undefined || to === undefined) return "Enter times as minutes and seconds, like 05:30.";
  if (to <= from) return "The end must be after the start.";
  if (limits && to - from > limits.coded_max_duration_s * MS_PER_S) {
    return `The coded span can be at most ${formatMinutes(limits.coded_max_duration_s)} minutes. Choose a shorter span.`;
  }
  return undefined;
}

/** The `coded_span` body field; undefined for a blank or invalid span. */
export function codedSpanBody(start: string, end: string): CodedSpan | undefined {
  if (codedSpanIssue(start, end) !== undefined) return undefined;
  const from = parseClock(start);
  const to = parseClock(end);
  return from === undefined || to === undefined ? undefined : { start_ms: from, end_ms: to };
}

/** Field message for a 422 `invalid_coded_span`. The message is chosen locally; server text is never shown. */
export const /** Put the server's invalid-range response next to the excerpt fields using local wording. */ codedSpanIssueFromApi = (err: ApiError): string | undefined =>
  hasErrorCode(err, ErrorCode.INVALID_CODED_SPAN) ? "Check the coded span: the end must be after the start, within the session." : undefined;
