import { NOTE, Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@ds';
import { ComboTag } from '../../ui/ComboTag';
import type { ModelLane, TranscriptTurn } from '../compareApi';
import { followRow, laneLabel, RepeatCode } from './lineShared';

/** Show the dataset's saved quality label below the human heading. */
export function HumanQualityLabel({ value }: { value: string | null }) {
 return <span className={`${NOTE} line-verbatim block font-normal normal-case`}>Quality label: {value ?? 'n/a'}</span>;
}

/** Show the transcript and its codes with a keyboard-accessible control in each transcript row. */
export function LaneTable({ turns, selected, human, qualityLabel, lane, showReasons, letter, index, isDisagreement, inspect, setTrigger }: {
 turns: TranscriptTurn[]; selected: string[]; index: (key: string) => number; human: Record<string, string[]>; lane: (key: string) => ModelLane | undefined; showReasons: boolean;
 qualityLabel: string | null;
 isDisagreement?: (turn: TranscriptTurn) => boolean;
 letter: (key: string) => string;
 inspect: (turnId: string, trigger: HTMLElement) => void; setTrigger: (turnId: string, node: HTMLButtonElement | null) => void;
}) {
 return <div className="line-lanes" role="presentation" onClick={followRow}>
  <Table>
   <caption className="py-3 text-left">
    Transcript and saved line codes
    <span className="line-mobile-quality" aria-hidden="true"><HumanQualityLabel value={qualityLabel} /></span>
   </caption>
   <TableHeader><TableRow><TableHead scope="col">Transcript</TableHead><TableHead scope="col">Human <HumanQualityLabel value={qualityLabel} /></TableHead>{selected.map((key, position) => (
    <TableHead scope="col" key={key} className={position > 0 ? 'line-lane-low' : undefined}><ComboTag index={index(key)} letter={letter(key)} /></TableHead>
   ))}</TableRow></TableHeader>
   <TableBody>{turns.map(turn => <TableRow key={turn.id} data-turn={turn.id} className={isDisagreement?.(turn) ? 'ui-row-danger bg-score-low-bg' : undefined}>
    <TableCell data-label="Transcript" data-transcript>
     <button type="button" className="line-verbatim line-transcript-trigger" ref={node => setTrigger(turn.id, node)} aria-haspopup="dialog" aria-label={turn.text.trim() ? undefined : 'Line details'} onClick={event => inspect(turn.id, event.currentTarget)}>{turn.text}</button>
    </TableCell>
    <TableCell data-label="Human" data-human>{laneLabel(human[turn.id])}</TableCell>
    {selected.map((key, position) => {
     const model = lane(key);
     const codes = model?.missing ? undefined : model?.turns[turn.id];
     const reasons = showReasons ? model?.reasons[turn.id] ?? [] : [];
     const repeats = Math.max(1, codes?.length ?? 0, reasons.length);
     return <TableCell key={key} data-label={letter(key)} className={position > 0 ? 'line-lane-low' : undefined}>
      {Array.from({ length: repeats }, (_, repeat) => <RepeatCode key={repeat} codes={codes?.[repeat]}>
       {reasons[repeat]?.map((reason, reasonIndex) => {
        const text = model?.supports_reasons ? reason.rationale || 'reason withheld' : reason.quote && `"${reason.quote}"`;
        return text ? <p key={reasonIndex} className={`${NOTE} line-verbatim mt-1`}>{text}</p> : null;
       })}
      </RepeatCode>)}
     </TableCell>;
    })}
   </TableRow>)}</TableBody>
  </Table>
  {turns.length === 0 && <p>No matching lines</p>}
 </div>;
}
