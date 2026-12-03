import { Button } from '@ds';
import { ApiError } from '../../api';
import type { Snippet } from '../compareApi';

export const changedTranscriptMessage = 'The saved transcript changed since this run; lines cannot be shown.';

/** Give changed transcripts a specific message, show other request errors, and offer a retry. */
export function ErrorNotice({ error, retry }: { error: unknown; retry: () => void }) {
 return <div role="alert">{error instanceof ApiError && error.code === 'transcript_changed' ? changedTranscriptMessage : error instanceof Error ? error.message : 'Could not load saved output.'}<Button onClick={retry}>Retry</Button></div>;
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
