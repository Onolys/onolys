import type { RefObject } from 'react';
import { AppDialog } from '../../ui/AppDialog';
import { ComboTag } from '../../ui/ComboTag';
import type { CompareTurn, ModelLane } from '../compareApi';
import { ErrorNotice, laneLabel, RepeatCode, Snippets } from './lineShared';

/** Show the graded line in its saved conversation, with human codes and each run's reasons. */
export function LinePopup({ turnId, selected, letter, index, loaded, lane, retry, onClose, returnFocus }: {
 turnId: string | undefined; selected: string[]; letter: (key: string) => string; index: (key: string) => number;
 lane: (key: string) => ModelLane | undefined;
 loaded: { data?: CompareTurn; error?: unknown; pending?: boolean } | undefined;
 retry: () => void; onClose: () => void; returnFocus: RefObject<HTMLElement | null>;
}) {
 const turn = loaded?.data;
 const context = turn?.context ?? [];
 return <AppDialog open={Boolean(turnId)} onOpenChange={open => { if (!open) onClose(); }} title="Line details" returnFocus={returnFocus}>
  <div className="line-dialog">
   {context.length > 0 ? <ol aria-label="Conversation context" className="line-context">
    {context.map(item => <li key={item.id} className="line-verbatim" data-graded-line={item.id === turnId ? '' : undefined}>
     <strong>{item.is_clinician ? 'P' : 'C'}:</strong> {item.text}
    </li>)}
   </ol> : turn && <p className="line-verbatim">{turn.text}</p>}
   {!loaded && <p role="status">Loading line…</p>}
   {loaded?.error !== undefined && <ErrorNotice error={loaded.error} retry={retry} pending={Boolean(loaded.pending)} />}
   {turn && <>
    <section className="line-dialog-card"><h3 className="line-dialog-heading">Human</h3>
     <p>{laneLabel(turn.human?.codes)}</p>
     {turn.human?.note != null && <p className="line-verbatim">{turn.human.note}</p>}
    </section>
    {selected.map(key => {
     const item = turn.combos[key];
     const model = lane(key);
     return <section key={key} className="line-dialog-card"><h3 className="line-dialog-heading"><ComboTag index={index(key)} letter={letter(key)} /></h3>
      {item?.codes.length && !item.missing ? item.codes.map((codes, index) => {
       const repeat = model?.repeat_indices[index] ?? index;
       const reasons = item.rationales.filter(snippet => snippet.repeat === repeat);
       return <RepeatCode key={repeat} codes={codes}><Snippets snippets={reasons} showRationale={model?.supports_reasons !== false} /></RepeatCode>;
      }) : <p>—</p>}
     </section>;
    })}
   </>}
  </div>
 </AppDialog>;
}
