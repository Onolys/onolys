import { useRef, useState } from 'react';
import { Button, StatusChip } from '@ds';
import type { EvalApi, RunDetail } from '../api';
import { engineVersionLabel } from '../run/engineVersion';
import { PartialBadge } from '../run/RunStatus';
import { RunConfigDialog } from '../run/RunConfigDialog';
import { StatTile } from '../ui/StatTile';
import type { ReportMeta } from './report/types';
import { EvalLink } from './CompareLink';
import { EngineChangesDialog } from './EngineChangesDialog';
import { isDetection, type Task } from '../tasks';
import './comparisonHeader.css';

/** Show the saved task and engine revisions alongside comparison actions. */
export function ComparisonHeader({ api, data, run, runId, task }: {
 api: Pick<EvalApi, 'engineChangelog'>; data: ReportMeta; run?: RunDetail; runId?: string; task: Task;
}) {
 const [config, setConfig] = useState<RunDetail | null>(null);
 const trigger = useRef<HTMLElement | null>(null);
 const [showChanges, setShowChanges] = useState(false);
 const changesTrigger = useRef<HTMLButtonElement>(null);
 const versions = data.combos.map(combo => combo.engine_version);
 const after = Math.min(...versions);
 const upto = Math.max(...versions);
 const versionsDiffer = after < upto;
 const cov = data.coverage;
 const engines = [...new Set(data.combos.map(combo => `${combo.engine} · ${engineVersionLabel(combo.engine_version)}`))];
 return <header className="compare-header">
  <div className="compare-title">
   <div className="compare-title-row"><EvalLink state={runId ? { view: 'run', run: runId } : { view: 'history' }} className="compare-back"><span aria-hidden="true">←</span> {runId ? 'Back to run' : 'Back to history'}</EvalLink>
    <h1>{runId ? `Compare - ${data.header.name || runId}` : 'Compare runs'}</h1>
    <PartialBadge run={{ status: cov.eval_status, cancelled_at: cov.cancelled_at, ...data.header.progress }}/>
    {data.header.pairing.paired < data.header.pairing.of && <StatusChip tone="muted">paired on {data.header.pairing.paired} of {data.header.pairing.of} sessions</StatusChip>}
    {versionsDiffer && <Button type="button" variant="outline" size="sm" ref={changesTrigger} onClick={() => setShowChanges(true)}>Show changes</Button>}
    {run && <Button type="button" variant="outline" size="sm" onClick={event => { trigger.current = event.currentTarget; setConfig(run); }}>Config</Button>}</div>
  </div>
  <div className="compare-cards">
   <StatTile label="Task" value={isDetection(task) ? 'Clinician detection' : 'MITI coding'}/>
   <StatTile label="Engine + version" value={engines.join(', ')}/>
  </div>
  {versionsDiffer && <EngineChangesDialog load={api.engineChangelog} after={after} upto={upto} open={showChanges}
   onClose={() => setShowChanges(false)} returnFocus={changesTrigger} />}
  <RunConfigDialog run={config} returnFocus={trigger} onClose={() => setConfig(null)}/>
 </header>;
}
