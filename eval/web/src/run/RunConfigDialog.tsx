import type { RefObject } from 'react';
import { CopyButton, StatusChip, Disclosure } from '@ds';
import type { RunSummary } from '../api';
import { prettyJson } from '../JsonViewer';
import { AppDialog } from '../ui/AppDialog';
import { JsonBlock } from '../ui/JsonBlock';
import { StatTile } from '../ui/StatTile';

/** The saved public configuration, without unit output or private storage references. */
export function savedConfiguration(run: RunSummary) {
  return {
    name: run.name, description: run.description, input: run.input,
    change_goal: run.change_goal, language: run.language, coded_span: run.coded_span,
    engine: run.engine, combo: run.combo, combo_key: run.combo_key, repeats: run.repeats,
    engine_version: run.engine_version, engine_git_sha: run.engine_git_sha, eval_git_sha: run.eval_git_sha,
  };
}
const dash = '—';

/** Every session id as a small chip, or a dash when the run has none (an upload). */
function sessionChips(run: RunSummary) {
  const ids = 'session_ids' in run.input ? run.input.session_ids : [];
  return ids.length === 0 ? dash : <span className="ui-config-sessions">{ids.map(id => <StatusChip key={id} tone="neutral" className="font-mono">{id}</StatusChip>)}</span>;
}

/** Shared "Config" popup (run page, History): key-fact tiles, combo, raw JSON behind a disclosure, Copy. */
export function RunConfigDialog({ run, onClose, returnFocus }: { run: RunSummary | null; onClose: () => void; returnFocus: RefObject<HTMLElement | null> }) {
  const json = run ? prettyJson(savedConfiguration(run)) : '';
  const onOpenChange = (open: boolean) => { if (!open) onClose(); };
  return <AppDialog open={run !== null} onOpenChange={onOpenChange} title="Run configuration" returnFocus={returnFocus}
    description={run ? <>Saved with run <code>{run.run_id}</code></> : undefined}
    footer={<CopyButton value={json} feedback="status" size="default"
      failureMessage="Could not copy. Expand the raw JSON and select it to copy manually." />}>
    {run && <div className="ui-config">
      <div className="ui-config-tiles">
        <StatTile label="Dataset" value={'dataset_id' in run.input ? run.input.dataset_id : 'Uploaded recording'} />
        <StatTile className="ui-config-wide" label="Sessions" value={sessionChips(run)} />
        <StatTile label="Attempts / cell" value={run.repeats} />
        <StatTile label="Change goal" value={run.change_goal || dash} />
        <StatTile label="Language" value={run.language || dash} />
        <StatTile label="Engine version" value={`v${run.engine_version} · ${run.engine_git_sha}`} />
      </div>
      <div><h3 className="ui-config-heading">Combo</h3><div className="ui-config-combo">
        {[run.engine, run.combo.model, run.combo.tier, run.combo.effort].map((part, index) => <StatusChip key={index} tone="neutral" className="font-mono">{part}</StatusChip>)}
      </div></div>
      <Disclosure label="Show raw JSON"><JsonBlock json={json} label="Run configuration (JSON)" /></Disclosure>
    </div>}
  </AppDialog>;
}
