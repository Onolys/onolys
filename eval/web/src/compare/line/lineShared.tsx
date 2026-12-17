import { ApiErrorCode } from '../../../../../onolys/web/src/api/errorCodes';
import { Button } from '@ds';
import { ApiError } from '../../api';
import type { MouseEvent, ReactNode } from 'react';
import type { Snippet } from '../compareApi';

export const changedInputsMessage = 'The saved inputs changed since this run.';

/** Give a conflict a generic changed-inputs message (the code does not name the cause), show other request errors, and offer a retry. */
export function ErrorNotice({ error, retry, pending }: { error: unknown; retry: () => void; pending: boolean }) {
 return <div role="alert">{error instanceof ApiError && error.code === ApiErrorCode.CONFLICT ? changedInputsMessage : error instanceof Error ? error.message : 'Could not load saved output.'}<Button pending={pending} onClick={retry}>Retry</Button></div>;
}
/** Show a saved repeat's codes directly above its own reasoning or evidence. */
export function RepeatCode({ codes, children }: { codes: string[] | undefined; children?: ReactNode }) {
 return <div className="line-repeat"><p>{laneLabel(codes)}</p>{children}</div>;
}

/** Join codes for one repeat in display order. */
export function laneLabel(codes: string[] | undefined) {
 return codes?.length ? codes.join(', ') : '—';
}

/** Show verified evidence and, when supported, the saved rationale verbatim. */
export function Snippets({ snippets, showRationale = true }: { snippets: Snippet[]; showRationale?: boolean }) {
 return <>{snippets.map((snippet, i) => <article key={i}>
  {showRationale && <p className="line-verbatim">{snippet.rationale === '' ? 'withheld' : snippet.rationale}</p>}
  {snippet.quote_verified && snippet.quote != null && <blockquote className="line-verbatim">{snippet.quote}</blockquote>}
  {snippet.evidence?.map((item, j) => <blockquote key={j} className="line-verbatim">{item.quote}</blockquote>)}
 </article>)}</>;
}

/** Let a primary pointer click anywhere in a row activate its keyboard-accessible control. */
export function followRow(event: MouseEvent<HTMLDivElement>) {
 if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
 if (!(event.target instanceof Element) || event.target.closest('a, button')) return;
 event.target.closest('tbody tr')?.querySelector<HTMLElement>('a, button')?.click();
}
