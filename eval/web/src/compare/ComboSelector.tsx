import { Checkbox, NOTE } from '@ds';
import { useRef } from 'react';
import { ComboTag } from '../ui/ComboTag';
import type { ComboLegendEntry } from './compareTypes';
import './comboPicker.css';

export interface RunChoice {
 legend: ComboLegendEntry & { index: number };
 failure?: string;
}

/** Show selected AI runs and let users narrow the comparison. */
export function ComboSelector({ choices, onRemove }: {
 choices: RunChoice[]; onRemove: (key: string) => void;
}) {
 const group = useRef<HTMLDivElement>(null);
 const reason = choices.length === 1 ? 'Keep at least one run selected' : undefined;
 return <section className="compare-picker" aria-label="Compare runs">
  <p className={NOTE}>Human is always shown.</p>
  <div ref={group} tabIndex={-1} role="group" aria-label="Runs to compare" className="compare-choices">
   {choices.map(({ legend, failure }) => <label key={legend.combo.combo_key} className="compare-choice" title={reason}>
    <Checkbox checked disabled={Boolean(reason)} aria-label={legend.label} aria-description={reason}
     onCheckedChange={() => {
      if (reason) return;
      group.current?.focus();
      onRemove(legend.combo.combo_key);
     }} />
    <ComboTag index={legend.index} letter={legend.letter}/>
    <span>{legend.label}</span>
    {failure && <span className="picker-fail">failed: {failure}</span>}
   </label>)}
  </div>
 </section>;
}
