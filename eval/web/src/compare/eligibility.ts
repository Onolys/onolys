import type { RunSummary } from '../api';
import { MAX_COMPARE_COMBOS } from '../constants';
import { canCompareRun } from '../run/RunStatus';

/** Check the whole selection using the input references in the run directory. */
export function comparisonIssue(runs: readonly RunSummary[]): string | undefined {
 const [first, ...others] = runs;
 if (!first) return;
 if (runs.length > MAX_COMPARE_COMBOS) return `Compare up to ${MAX_COMPARE_COMBOS} runs`;
 if (!runs.every(canCompareRun)) return 'Some selected runs have no finished results';
 if (others.some(run => run.task !== first.task)) return 'Choose runs of the same task';
 const input = first.input;
 if ('upload_id' in input) {
  const upload = input.upload_id;
  if (others.some(({ input }) => !('upload_id' in input) || input.upload_id !== upload)) return 'Choose runs from the same upload';
  if (others.some(run => run.session_set_hash !== first.session_set_hash)) return 'Choose runs with the same saved upload inputs';
 } else {
  const dataset = input.dataset_id;
  if (others.some(({ input }) => !('dataset_id' in input) || input.dataset_id !== dataset)) return 'Choose runs from the same dataset';
  const shared = input.session_ids.some(id => others.every(({ input }) => 'session_ids' in input && input.session_ids.includes(id)));
  if (!shared) return 'Choose runs with at least one shared session';
  const singleSessionHashes = runs.filter(({ input }) => 'session_ids' in input && input.session_ids.length === 1)
   .map(run => run.session_set_hash);
  if (new Set(singleSessionHashes).size > 1) return 'Choose runs with at least one matching saved session';
 }
}
