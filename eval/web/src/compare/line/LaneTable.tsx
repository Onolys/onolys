import { LINE_NONE } from '../../constants';
import { ComboTag } from '../../ui/ComboTag';
import type { ModelLane } from '../compareApi';
import '../lineView.css';
import { Button, NOTE, StatusChip, Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@ds';

export interface LaneTurn { id: string; speaker: string; is_clinician: boolean; text: string }
/** Speaker chip text: a bare id like A/B becomes "Speaker A" so it is never mistaken for a combo tag letter; names/roles pass through. */
export const /** Leave longer speaker names and roles as supplied in the transcript. */ speakerLabel = (speaker: string) => (speaker.length <= 2 ? `Speaker ${speaker}` : speaker);
export const /** Join codes for one lane and use the explicit none label for an empty list. */ laneLabel = (value: string[]) => value.length ? value.join(', ') : LINE_NONE;

/** Show the dataset's saved quality label below the human heading, with n/a for a missing value. */
export function HumanQualityLabel({ value }: { value: string | null }) {
 return <span className={`${NOTE} line-verbatim block font-normal normal-case`}>Quality label: {value ?? 'n/a'}</span>;
}

/**
 * Transcript lane table: turn, speaker chip, text, human lane, one column per combo lane (at most 4; the Combo lanes filter picks which).
 * The first selected combo stays visible at medium widths. On narrow screens all lanes are stacked in cards.
 */
export function LaneTable({ turns, selected, human, qualityLabel, lane, showReasons, letter, index, unavailable, isDisagreement, inspect, setTrigger }: {
 turns: LaneTurn[]; selected: string[]; index: (key: string) => number; human: Record<string, string[]>; lane: (key: string) => ModelLane | undefined; showReasons: boolean;
 qualityLabel: string | null;
 letter: (key: string) => string; unavailable: (key: string, turnId: string) => string | null;
 isDisagreement: (turnId: string) => boolean;
 inspect: (turnId: string, trigger: HTMLElement) => void; setTrigger: (turnId: string, node: HTMLButtonElement | null) => void;
}) {
 return <div className="line-lanes">
  <Table>
   <caption className="py-3 text-left">
    Transcript and saved line codes
    <span className="line-mobile-quality" aria-hidden="true"><HumanQualityLabel value={qualityLabel} /></span>
   </caption>
   <TableHeader><TableRow><TableHead scope="col">Turn</TableHead><TableHead scope="col">Speaker</TableHead><TableHead scope="col">Transcript</TableHead><TableHead scope="col">Human <HumanQualityLabel value={qualityLabel} /></TableHead>{selected.map((key, position) => (
    <TableHead scope="col" key={key} className={position > 0 ? 'line-lane-low' : undefined}><ComboTag index={index(key)} letter={letter(key)} /></TableHead>
   ))}</TableRow></TableHeader>
   <TableBody>{turns.map(turn => {
    const flagged = isDisagreement(turn.id);
    return <TableRow key={turn.id} data-turn={turn.id} className={flagged ? 'line-disagree' : undefined}>
     <TableHead scope="row" data-label="Turn"><span className="line-turn-id">{turn.id}</span> <Button type="button" variant="outline" size="xs" ref={node => setTrigger(turn.id, node)} aria-label={`Inspect turn ${turn.id}`} onClick={event => inspect(turn.id, event.currentTarget)}>Inspect</Button>{flagged && <span aria-label="Disagreement"> <StatusChip tone="differs">Disagrees</StatusChip></span>}</TableHead>
     <TableCell data-label="Speaker" className="line-verbatim"><StatusChip tone={turn.is_clinician ? 'progress' : 'neutral'}>{speakerLabel(turn.speaker)}</StatusChip></TableCell>
     <TableCell data-label="Transcript" data-transcript className="line-verbatim">{turn.text}</TableCell>
     <TableCell data-label="Human" data-human>{human[turn.id] === undefined ? '' : laneLabel(human[turn.id])}</TableCell>
     {selected.map((key, position) => {
      const model = lane(key);
      return <TableCell key={key} data-label={`Combo ${letter(key)}`} className={position > 0 ? 'line-lane-low' : undefined}>
       <p className="line-chip">{unavailable(key, turn.id) ?? model?.turns[turn.id]?.map(laneLabel).join(' / ') ?? ''}</p>
       {showReasons && model?.reasons[turn.id]?.flatMap((reasons, repeatIndex) => reasons.map((reason, reasonIndex) => {
        const text = model.supports_reasons ? reason.rationale || 'reason withheld' : reason.quote && `"${reason.quote}"`;
        if (!text) return null;
        const repeat = model.repeat_indices[repeatIndex];
        const prefix = model.repeats > 1 || repeat > 0 ? `r${repeat + 1} ` : '';
        return <div key={`${repeat}-${reasonIndex}`} className={`${NOTE} line-verbatim mt-1`}>{prefix}{reason.code}: {text}</div>;
       }))}
      </TableCell>;
     })}
    </TableRow>;
   })}</TableBody>
  </Table>
  {turns.length === 0 && <p>No matching lines</p>}
  <p className={`${NOTE} mt-2`}>How to read: Human cells are blank when no label was saved; none means an explicitly empty label. A warning mark flags a disagreement. Combo codes appear in repeat order.</p>
 </div>;
}
