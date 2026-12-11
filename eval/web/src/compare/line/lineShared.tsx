import { ApiErrorCode } from '../../../../../onolys/web/src/api/errorCodes';
import { Button } from '@ds';
import { ApiError } from '../../api';
import type { Snippet } from '../compareApi';

export const changedInputsMessage = 'The saved inputs changed since this run.';

/** Give a conflict a generic changed-inputs message (the code does not name the cause), show other request errors, and offer a retry. */
export function ErrorNotice({ error, retry, pending }: { error: unknown; retry: () => void; pending: boolean }) {
 return <div role="alert">{error instanceof ApiError && error.code === ApiErrorCode.CONFLICT ? changedInputsMessage : error instanceof Error ? error.message : 'Could not load saved output.'}<Button pending={pending} onClick={retry}>Retry</Button></div>;
}
/** Show verified evidence and, when supported, the saved rationale verbatim. */
export function Snippets({ snippets, showRationale = true }: { snippets: Snippet[]; showRationale?: boolean }) {
 return <>{snippets.map((snippet, i) => <article key={i}>
  <p>Repeat {snippet.repeat}</p>
  {showRationale && <p className="line-verbatim">{snippet.rationale === '' ? 'withheld' : snippet.rationale}</p>}
  {snippet.quote_verified && snippet.quote != null && <blockquote className="line-verbatim">{snippet.quote}</blockquote>}
  {snippet.evidence?.map((item, j) => <blockquote key={j}><span>{item.turn_id}</span><p className="line-verbatim">{item.quote}</p></blockquote>)}
 </article>)}</>;
}
