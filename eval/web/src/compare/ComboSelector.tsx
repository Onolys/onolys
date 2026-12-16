import { Checkbox, NOTE } from '@ds';
import { engineVersionLabel } from '../run/engineVersion';
import { ComboTag } from '../ui/ComboTag';
import type { ComboLegendEntry } from './compareTypes';
import './comboPicker.css';

export interface RunChoice {
 key: string;
 letter: string;
 index: number;
 legend?: ComboLegendEntry;
 failure?: string;
}

/** Include the engine and version in every checkbox label, keeping saved duplicate-run numbers. */
function choiceLabel({ combo, label }: ComboLegendEntry) {
 const config = [combo.model, combo.tier, combo.effort].filter(Boolean).join('/');
 const suffix = label.match(/ · Run \d+$/)?.[0] ?? '';
 return config ? `${combo.engine} · ${config} (${engineVersionLabel(combo.engine_version)})${suffix}` : `${combo.engine} (${engineVersionLabel(combo.engine_version)})${suffix}`;
}

/** Keep every candidate visible and require one checked run to compare. */
export function ComboSelector({ choices, selected, onToggle }: {
 choices: RunChoice[]; selected: string[]; onToggle: (key: string) => void;
}) {
 return <section className="compare-picker" aria-label="Compare runs">
  <p className={NOTE}>Human is always shown.</p>
  <div role="group" aria-label="Runs to compare" className="compare-choices">
   {choices.map(({ key, letter, index, legend, failure }) => {
    const checked = selected.includes(key);
    const reason = checked && selected.length === 1 ? 'Keep at least one run selected' : undefined;
    const label = legend ? choiceLabel(legend) : key;
    return <label key={key} className="compare-choice" title={reason}>
     <Checkbox checked={checked} disabled={Boolean(reason)} aria-label={`${letter} · ${label}`} aria-description={reason}
      onCheckedChange={() => onToggle(key)} />
     <ComboTag index={index} letter={letter}/>
     <span>{label}</span>
     {failure && <span className="picker-fail">failed: {failure}</span>}
    </label>;
   })}
  </div>
 </section>;
}
