import { Checkbox, NOTE } from '@ds';
import { ComboTag } from '../ui/ComboTag';
import { MAX_COMPARE_COMBOS } from '../constants';
import './comboPicker.css';

export interface RunChoice {
 key: string;
 label: string;
 reason?: string;
 failure?: string;
 index?: number;
 letter?: string;
}

/** Change the selected AI runs for every comparison view. */
export function ComboSelector({ options, selected, onChange }: {
 options: RunChoice[]; selected: string[]; onChange: (keys: string[]) => void;
}) {
 return <section className="compare-picker" aria-label="Compare runs">
  <p className={NOTE}>Human is always shown. Pick up to {MAX_COMPARE_COMBOS} runs to compare.</p>
  <div role="group" aria-label="Runs to compare" className="compare-choices">
   {options.map(option => {
    const checked = selected.includes(option.key);
    const reason = checked
     ? selected.length === 1 ? 'Keep at least one run selected' : undefined
     : selected.length >= MAX_COMPARE_COMBOS ? `Compare up to ${MAX_COMPARE_COMBOS} runs` : option.reason;
    return <label key={option.key} className="compare-choice" title={reason}>
     <Checkbox checked={checked} disabled={Boolean(reason)} aria-label={option.label} aria-description={reason}
      onCheckedChange={value => {
       if (reason) return;
       onChange(value ? [...selected, option.key] : selected.filter(key => key !== option.key));
      }} />
     {option.index !== undefined && <ComboTag index={option.index} letter={option.letter}/>}
     <span>{option.label}</span>
     {option.failure && <span className="picker-fail">failed: {option.failure}</span>}
    </label>;
   })}
  </div>
 </section>;
}
