import { useCallback, useEffect, useRef, useState, type CSSProperties } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { ChevronDown } from 'lucide-react';
import { Badge, Button, NOTE, Checkbox, formatDate, Input, RadioGroup, RadioGroupItem, Select, SlowStartNotice, Textarea } from '@ds';
import { sourceFields, originalMedia } from '../sourceMedia';
import { DuplicateRunsError, type CodedSpan, type Dataset, type DatasetError, type DatasetMetadata, type DuplicateRun, type EvalApi, type Mode, type Options, type RunInput, type Selection, type Upload, type UploadInput } from '../api';
import { apiKey, evalOptionsQuery } from '../queries';
import { AppDialog } from '../ui/AppDialog';
import { DatasetPreviewDialog } from './DatasetPreviewDialog';
import { DatasetErrorBanner } from '../DatasetErrorBanner';
import { buildCompareUrl } from '../compare/compareUrl';
import { CODING_TASK, DEFAULT_DATASET_ID, DEFAULT_SESSIONS, MAX_DESCRIPTION_CHARS, MAX_GOAL_CHARS, MAX_NAME_CHARS, MAX_UNITS, MAX_UPLOAD_MIB, POLL_MS, UPLOAD_ACCEPT, pollBackoff } from '../constants';
import { isDetection, type Task } from '../tasks';
import { comboKey, countText, effortsFor, modelChoices, modelMap, planCount, restrictSelection, taskModels, tiersFor, tooLargeMessage, validateSelection } from './matrix';

type Action = 'prepare' | 'confirm' | 'start' | 'override' | 'retry';
type LoadSource = 'options' | 'datasets' | 'dataset';

const emptySelection: Selection = { models: [], tiers: [], efforts: [] };
const /** Show the error's message or a generic retry prompt for other thrown values. */ message = (error: unknown) => error instanceof Error ? error.message : 'Something went wrong. Please try again.';
const /** Remove a selected option or append a newly picked one after the existing selections. */ toggle = (values: string[], value: string) => values.includes(value) ? values.filter(v => v !== value) : [...values, value];

/** Labelled design-system checkbox (as in prod forms). */
function Check({ checked, disabled, onChange, children }: { checked: boolean; disabled?: boolean; onChange: (checked: boolean) => void; children: React.ReactNode }) {
  return <label><Checkbox className="size-5 min-h-5 min-w-5" checked={checked} disabled={disabled} onCheckedChange={value => onChange(value === true)} />{children}</label>;
}

/** Configure a dataset or upload, preview the workload and prompt for a decision when matching runs exist. */
export function NewRun({ api, onLaunchCreated }: { api: EvalApi; onLaunchCreated: (ids: string[]) => void }) {
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [task, setTask] = useState<Task>(CODING_TASK);
  const queryClient = useQueryClient();
  const [mode, setMode] = useState<Mode>('dataset');
  const [options, setOptions] = useState<Options>();
  const [optionsLoading, setOptionsLoading] = useState(true);
  const [datasets, setDatasets] = useState<DatasetMetadata[]>([]);
  const [datasetErrors, setDatasetErrors] = useState<DatasetError[]>([]);
  const [pickedDatasetId, setPickedDatasetId] = useState('');
  // Hosting previews can load a catalog from the deployed API during a rollout.
  const availableDatasets = datasets.filter(item => item.supported_tasks?.includes(task) !== false);
  const selectedDataset = availableDatasets.find(item => item.dataset_id === pickedDatasetId)
    ?? availableDatasets.find(item => item.dataset_id === DEFAULT_DATASET_ID) ?? availableDatasets[0];
  const datasetId = selectedDataset?.dataset_id ?? '';
  const [previewOpen, setPreviewOpen] = useState(false);
  const previewButton = useRef<HTMLButtonElement>(null);
  const [dataset, setDataset] = useState<Dataset>();
  const [sessionLimit, setSessionLimit] = useState<number>();
  const [engines, setEngines] = useState<string[]>([]);
  const [selection, setSelection] = useState<Selection>(emptySelection);
  const [repeats, setRepeats] = useState<1 | 3>(1);
  const [file, setFile] = useState<File>();
  const [gold, setGold] = useState<File>();
  const [goal, setGoal] = useState('');
  const [language, setLanguage] = useState('');
  const [overrideSpan, setOverrideSpan] = useState(false);
  const [spanUnit, setSpanUnit] = useState('turns');
  const [spanStart, setSpanStart] = useState('0');
  const [spanEnd, setSpanEnd] = useState('');
  const [saved, setUpload] = useState<Upload>();
  const [clinician, setClinician] = useState('');
  const [pending, setPending] = useState<Action | null>(null);
  const inFlight = useRef(false);
  const startButton = useRef<HTMLButtonElement>(null);
  const [duplicates, setDuplicates] = useState<{ input: RunInput; matches: DuplicateRun[] } | null>(null);
  const [error, setError] = useState('');
  const [loadAttempt, setLoadAttempt] = useState(0);
  const [datasetListAttempt, setDatasetListAttempt] = useState(0);
  const [reload, setReload] = useState<{ attempt: number; sources: LoadSource[] } | null>(null);
  const [errorKind, setErrorKind] = useState<'load' | 'action'>('load');
  const lastAction = useRef<(() => Promise<void>) | undefined>(undefined);
  const busy = pending !== null || reload !== null;
  const finishReload = useCallback((attempt: number, source: LoadSource) => {
    setReload(current => {
      if (current?.attempt !== attempt || !current.sources.includes(source)) return current;
      const sources = current.sources.filter(item => item !== source);
      return sources.length ? { attempt, sources } : null;
    });
  }, []);
  // Transcription status: the first check waits one interval; failures back off and keep retrying.
  const polling = mode === 'upload' && saved?.status === 'transcribing';
  const transcription = useQuery({
    queryKey: ['upload', apiKey(api), saved?.upload_id],
    queryFn: ({ signal }) => api.getUpload(saved!.upload_id, signal),
    enabled: polling,
    initialData: saved,
    staleTime: Infinity,
    refetchInterval: current => current.state.data?.status === 'transcribing' ? POLL_MS : false,
    refetchIntervalInBackground: true,
    retry: true,
    retryDelay: failures => pollBackoff(failures + 1),
    gcTime: 0,
  });
  const upload = polling && transcription.data?.upload_id === saved.upload_id ? transcription.data : saved;
  const uploadId = upload?.upload_id;
  const pollError = polling && transcription.failureReason ? message(transcription.failureReason) : '';

  useEffect(() => {
    let active = true;
    queryClient.fetchQuery(evalOptionsQuery(api, mode, mode === 'upload' ? uploadId : undefined)).then(result => {
      if (!active) return;
      const { defaults } = result;
      const choices = modelChoices(result, defaults.engines);
      setOptions(result);
      setTask(current => result.tasks.some(option => option.id === current) ? current : CODING_TASK);
      setEngines(defaults.engines);
      setSelection(choices.mixed ? defaults.selection : restrictSelection(choices.models, defaults.selection));
      setOptionsLoading(false);
    }).catch(e => { if (active) { setErrorKind('load'); setError(message(e)); setOptions(undefined); setEngines([]); setSelection(emptySelection); setOptionsLoading(false); } })
      .finally(() => { if (active) finishReload(loadAttempt, 'options'); });
    return () => { active = false; };
  }, [api, queryClient, mode, uploadId, loadAttempt, finishReload]);

  useEffect(() => {
    let active = true;
    api.datasets().then(result => {
      if (!active) return;
      setDatasets(result.datasets); setDatasetErrors(result.errors ?? []);
    }).catch(e => { if (active) { setErrorKind('load'); setError(message(e)); } })
      .finally(() => {
        if (!active) return;
        setDatasetListAttempt(loadAttempt);
        finishReload(loadAttempt, 'datasets');
      });
    return () => { active = false; };
  }, [api, loadAttempt, finishReload]);

  useEffect(() => {
    if (mode !== 'dataset' || loadAttempt !== datasetListAttempt) return;
    let active = true;
    const request = datasetId ? api.dataset(datasetId) : Promise.resolve(undefined);
    request.then(result => {
      if (!active || !result) return;
      setDataset(result);
    }).catch(e => { if (active) { setErrorKind('load'); setError(message(e)); } })
      .finally(() => { if (active) finishReload(loadAttempt, 'dataset'); });
    return () => { active = false; };
  }, [api, datasetId, mode, loadAttempt, datasetListAttempt, finishReload]);

  const invalidateUpload = () => {
    if (upload) setOptionsLoading(true);
    setUpload(undefined); setClinician(''); setError('');
  };
  const changeMode = (next: Mode) => {
    if (mode === next) return;
    setMode(next); setOptions(undefined); setOptionsLoading(true); setEngines([]); setSelection(emptySelection); setError('');
    setDataset(undefined); setSessionLimit(undefined);
  };
  const datasetReady = !!dataset && dataset.dataset_id === datasetId;
  const sessions = datasetReady ? dataset.sessions.filter(session => session.supported_tasks?.includes(task) !== false) : [];
  const totalSessions = sessions.length;
  const shownLimit = Math.min(sessionLimit ?? DEFAULT_SESSIONS, totalSessions);
  const sessionIds = sessions.slice(0, shownLimit).map(session => session.session_id);
  const startNumber = Number(spanStart), endNumber = Number(spanEnd);
  const spanValid = !overrideSpan || (spanStart !== '' && spanEnd !== '' && Number.isInteger(startNumber) && Number.isInteger(endNumber) && startNumber >= 0 && endNumber > startNumber);
  const codedSpan: CodedSpan | undefined = !overrideSpan || !spanValid ? undefined : spanUnit === 'turns' ? { start_turn: startNumber, end_turn: endNumber } : { start_ms: startNumber, end_ms: endNumber };
  const sessionCount = mode === 'dataset' ? sessionIds.length : 1;
  const tasks = options?.tasks ?? [];
  const detection = isDetection(task);
  const models = options?.models ?? [];
  const choices = detection ? { mixed: false, models: taskModels(options, task) } : modelChoices(options, engines);
  const validation = choices.mixed
    ? { error: 'A chat evaluation and a classifier evaluation cannot use the same model. Start them as separate runs.' }
    : validateSelection(modelMap(models), selection);
  const combos = validation.error === undefined ? validation.combos : [];
  const plan = planCount(sessionCount, detection ? null : engines, combos.length, repeats);
  const unitCount = plan.units;
  const tooLarge = unitCount > MAX_UNITS;
  const tiers = tiersFor(models, selection.models);
  const efforts = effortsFor(models, selection.tiers);
  const changeTask = (next: Task) => {
    if (task === next) return;
    const nextChoices = isDetection(next) ? taskModels(options, next) : modelChoices(options, engines).models;
    setTask(next);
    if (selectedDataset?.supported_tasks?.includes(next) === false) {
      setPickedDatasetId('');
      setDataset(undefined);
      setError('');
    }
    setSessionLimit(undefined);
    setSelection(cur => restrictSelection(nextChoices, cur));
  };
  const toggleEngine = (id: string) => {
    const next = toggle(engines, id);
    const nextChoices = modelChoices(options, next);
    setEngines(next);
    if (!nextChoices.mixed) setSelection(cur => restrictSelection(nextChoices.models, cur));
  };
  const pruneEfforts = (next: Selection): Selection => ({ ...next, efforts: next.efforts.filter(e => effortsFor(models, next.tiers).includes(e)) });
  const toggleModel = (id: string) => setSelection(cur => {
    if (!cur.models.includes(id)) return { ...cur, models: [...cur.models, id] };
    return restrictSelection(models.filter(m => m.id !== id), cur);
  });
  const toggleTier = (id: string) => setSelection(cur => cur.tiers.includes(id) ? pruneEfforts({ ...cur, tiers: cur.tiers.filter(t => t !== id) }) : { ...cur, tiers: [...cur.tiers, id] });
  const toggleEffort = (id: string) => setSelection(cur => ({ ...cur, efforts: toggle(cur.efforts, id) }));
  const canPrepare = !!file && !!goal.trim() && !!language.trim() && spanValid && !busy && !upload;
  const canStart = Boolean(options) && !duplicates && !busy && !optionsLoading && unitCount > 0 && !tooLarge && validation.error === undefined && (mode === 'dataset' ? datasetReady && sessionIds.length > 0 : upload?.status === 'ready' && !!goal.trim() && !!language.trim() && spanValid);

  const mutate = async (action: Action, operation: () => Promise<void>) => {
    if (inFlight.current) return;
    inFlight.current = true; setPending(action); setError(''); lastAction.current = operation;
    try { await operation(); } catch (e) { setErrorKind('action'); setError(message(e)); }
    finally { inFlight.current = false; setPending(null); }
  };
  const reloadChoices = () => {
    const attempt = loadAttempt + 1;
    const sources: LoadSource[] = ['options', 'datasets'];
    if (mode === 'dataset') sources.push('dataset');
    setError(''); setOptionsLoading(true); setReload({ attempt, sources }); setLoadAttempt(attempt);
  };
  const closeDuplicates = () => {
    if (inFlight.current) return;
    setDuplicates(null); setError('');
  };
  const saveUpload = () => {
    if (!canPrepare || !file) return;
    const input: UploadInput = { file, ...(gold ? { gold } : {}), change_goal: goal.trim(), language: language.trim(), ...(codedSpan ? { coded_span: codedSpan } : {}) };
    void mutate('prepare', async () => {
      const saved = await api.upload(input);
      setOptionsLoading(true); setUpload(saved); setClinician('');
    });
  };
  const launchRun = (input: RunInput) => void mutate(input.allow_duplicates ? 'override' : 'start', async () => {
    try {
      const launch = await api.start(input);
      setDuplicates(null);
      onLaunchCreated(launch.runs.map(run => run.run_id));
    } catch (e) {
      if (!(e instanceof DuplicateRunsError) || input.allow_duplicates) throw e;
      setDuplicates({ input, matches: e.matches });
    }
  });
  const runDetails = { ...(name ? { name } : {}), ...(description ? { description } : {}) };
  const startRun = () => {
    if (!canStart) return;
    const input: RunInput = {
      input: mode === 'dataset' ? { dataset_id: datasetId, session_ids: sessionIds } : { upload_id: upload!.upload_id },
      task, engines: detection ? [] : engines, selection, repeats, ...runDetails,
      ...(mode === 'upload' ? { change_goal: goal.trim(), language: language.trim(), ...(codedSpan ? { coded_span: codedSpan } : {}) } : {}),
    };
    launchRun(input);
  };

  return <section className="new-run">
    <DatasetErrorBanner errors={datasetErrors} />
    <h1>New run</h1>
    <p>{detection ? 'Compare how well models detect which speaker is the clinician.' : 'Compare MITI 4.2.1 coding across engines and human scores.'}</p>
    {!duplicates && (error || pending === 'retry' || reload) && <div role="alert">
      {error && <p>{error}</p>}
      {errorKind === 'action'
        ? <Button size="sm" type="button" disabled={busy} pending={pending === 'retry'} onClick={() => { const action = lastAction.current; if (action) void mutate('retry', action); }}>Retry</Button>
        : <Button size="sm" type="button" disabled={busy} pending={reload !== null} onClick={reloadChoices}>Reload choices</Button>}
    </div>}
    <form aria-busy={busy} onSubmit={event => { event.preventDefault(); startRun(); }}>
      <fieldset disabled={busy || optionsLoading}><legend>Task</legend>
        <RadioGroup className="choice-row" aria-label="Task" value={task} onValueChange={value => changeTask(value as Task)}>{tasks.map(({ id, label }) => <label key={id}><RadioGroupItem value={id} />{label}</label>)}</RadioGroup>
      </fieldset>
      <fieldset disabled={busy}><legend>Run details</legend>
        <label>Name (optional)<Input value={name} maxLength={MAX_NAME_CHARS} onChange={event => setName(event.target.value)} /></label>
        <label>Description (optional)<Textarea value={description} maxLength={MAX_DESCRIPTION_CHARS} rows={2} onChange={event => setDescription(event.target.value)} /></label>
      </fieldset>
      <fieldset disabled={busy}><legend>Input</legend>
        <RadioGroup className="choice-row" aria-label="Input source" value={mode} onValueChange={value => changeMode(value as Mode)}>{(['dataset', 'upload'] as const).map(value => <label key={value}><RadioGroupItem value={value} />{value === 'dataset' ? 'Dataset' : 'Upload'}</label>)}</RadioGroup>
        {mode === 'dataset' ? <>
          <div className="dataset-picker grid items-end gap-2 sm:grid-cols-[minmax(0,1fr)_auto]">
            <label className="my-0 min-w-0">
              Choose dataset
              <span className="relative min-w-0">
                <Select className="w-full appearance-none truncate pe-10 forced-colors:appearance-auto" value={datasetId} onChange={event => { setPickedDatasetId(event.target.value); setDataset(undefined); setSessionLimit(undefined); setError(''); }}>
                  <option value="" disabled>{datasets.length > 0 && !availableDatasets.length ? 'No datasets for this task' : 'Select a dataset'}</option>
                  {availableDatasets.map(d => <option key={d.dataset_id} value={d.dataset_id}>{d.title} (Original source: {originalMedia(d.source_media)})</option>)}
                </Select>
                <ChevronDown aria-hidden="true" className="pointer-events-none absolute end-3 top-1/2 size-4 -translate-y-1/2 forced-colors:hidden" />
              </span>
            </label>
            <Button type="button" variant="outline" ref={previewButton} disabled={!selectedDataset} onClick={() => setPreviewOpen(true)}>Preview dataset</Button>
          </div>
          {selectedDataset && <dl className="dataset-source" data-testid="dataset-source">{sourceFields(selectedDataset).map(field => <div key={field.label}><dt>{field.label}</dt><dd>{field.value}</dd></div>)}</dl>}
          {datasetReady && totalSessions > 0 && <label className="session-limit">Sessions to run: {shownLimit} of {totalSessions}<input type="range" style={{ '--range-fill': `${totalSessions <= 1 ? 100 : (shownLimit - 1) / (totalSessions - 1) * 100}%` } as CSSProperties} min={1} max={totalSessions} step={1} value={shownLimit} aria-valuetext={`${shownLimit} of ${totalSessions} sessions`} onChange={event => setSessionLimit(Number(event.target.value))} /></label>}
        </> : <>
          <label>Session file<Input type="file" accept={UPLOAD_ACCEPT} onChange={event => { invalidateUpload(); setFile(event.target.files?.[0]); }} /></label>
          <p className={NOTE}>Recordings up to {MAX_UPLOAD_MIB} MiB upload directly to storage. Keep this page open while the recording uploads.</p>
          <label>Gold file (optional)<Input type="file" accept=".json,application/json" onChange={event => { invalidateUpload(); setGold(event.target.files?.[0]); }} /></label>
          <label>Change goal<Input value={goal} maxLength={MAX_GOAL_CHARS} onChange={event => { invalidateUpload(); setGoal(event.target.value); }} /></label><small>{goal.length} / {MAX_GOAL_CHARS}</small>
          <label>Language<Input value={language} placeholder="e.g. en" onChange={event => { invalidateUpload(); setLanguage(event.target.value); }} /></label>
          <Check checked={overrideSpan} onChange={value => { invalidateUpload(); setOverrideSpan(value); }}>Override coded portion</Check>
          {overrideSpan && <fieldset><legend>Coded portion</legend><p className={NOTE}>Start is included; end is excluded. Turn numbers start at zero.</p>
            <label>Measure in<Select value={spanUnit} onChange={event => { invalidateUpload(); setSpanUnit(event.target.value); }}><option value="turns">Transcript turns</option><option value="ms">Milliseconds</option></Select></label>
            <label>Start<Input type="number" min="0" step="1" value={spanStart} onChange={event => { invalidateUpload(); setSpanStart(event.target.value); }} /></label>
            <label>End<Input type="number" min="1" step="1" value={spanEnd} onChange={event => { invalidateUpload(); setSpanEnd(event.target.value); }} /></label>
            {!spanValid && <p>Enter whole numbers with end greater than start.</p>}
          </fieldset>}
          {gold && overrideSpan && <p className={NOTE}>Human scores keep the coded portion in the gold file if it differs from your chosen portion.</p>}
          <Button size="sm" type="button" disabled={!canPrepare} pending={pending === 'prepare'} onClick={saveUpload}>Prepare upload</Button>
          {upload?.status === 'transcribing' && <p role="status">Transcribing recording…</p>}{pollError && <p role="status">Could not check transcription status ({pollError}). Still trying…</p>}
          {upload?.status === 'ready' && <p role="status">Upload ready: {file?.name}</p>}
          {upload?.status === 'failed' && <div role="alert"><p>{upload.error?.message || 'Could not prepare this recording. Please try again.'}</p><Button size="sm" type="button" onClick={invalidateUpload}>Try upload again</Button></div>}
          {upload?.status === 'awaiting_speakers' && <fieldset><legend>Pick the clinician</legend>
            <p>Choose the speaker who is the clinician in this session.</p>
            <RadioGroup className="grid gap-2" aria-label="Clinician speaker" value={clinician} onValueChange={setClinician}>{upload.speakers.map(s => <div key={s.speaker}><label><RadioGroupItem value={s.speaker} />{s.speaker}</label>{s.samples.map((sample, i) => <blockquote key={i}>{sample}</blockquote>)}</div>)}</RadioGroup>
            <Button size="sm" type="button" disabled={!clinician || busy} pending={pending === 'confirm'} onClick={() => void mutate('confirm', async () => { setUpload(await api.speakers(upload.upload_id, clinician)); })}>Confirm clinician</Button>
          </fieldset>}
        </>}
      </fieldset>
      <div className="configuration-row">
      {!detection && <fieldset disabled={busy || optionsLoading}><legend>Engines</legend>{optionsLoading && <p role="status">Loading choices…</p>}<SlowStartNotice pending={optionsLoading && !error} />{options?.engines.map(e => <Check key={e.id} checked={engines.includes(e.id)} onChange={() => toggleEngine(e.id)}>{e.label}</Check>)}</fieldset>}
      <fieldset disabled={busy || optionsLoading}><legend>Models</legend>{models.map(m => <Check key={m.id} checked={selection.models.includes(m.id)} disabled={!choices.models.includes(m)} onChange={() => toggleModel(m.id)}>{m.label}</Check>)}</fieldset>
      <fieldset disabled={busy || optionsLoading || choices.mixed}><legend>Tiers</legend>{tiers.map(t => <Check key={t.id} checked={selection.tiers.includes(t.id)} onChange={() => toggleTier(t.id)}>{t.id}</Check>)}</fieldset>
      <fieldset disabled={busy || optionsLoading || choices.mixed}><legend>Efforts</legend>{efforts.map(e => <Check key={e} checked={selection.efforts.includes(e)} onChange={() => toggleEffort(e)}>{e}</Check>)}</fieldset>
      </div>
      <label>Runs per cell<Select disabled={busy} value={repeats} onChange={event => setRepeats(Number(event.target.value) as 1 | 3)}><option value="1">1</option><option value="3">3</option></Select></label>
      <p className={NOTE}>Each repeat codes the same session again with each selected engine and model configuration. Choose 3 to compare variation between attempts.</p>
      <p className="planned" aria-live="polite">{countText(plan)}</p>
      {combos.length > 0 && <details><summary>Combos ({combos.length})</summary><ul>{combos.map(c => <li key={comboKey(c)}>{comboKey(c)}</li>)}</ul></details>}
      {tooLarge ? <p role="status">{tooLargeMessage(unitCount)}</p> : options && validation.error !== undefined && <p role="status">{validation.error}</p>}
      <Button size="sm" ref={startButton} type="submit" disabled={!canStart} pending={pending === 'start'}>Start run</Button>
    </form>
    {selectedDataset && <DatasetPreviewDialog api={api} dataset={selectedDataset} open={previewOpen}
      onOpenChange={setPreviewOpen} returnFocus={previewButton} />}
    <AppDialog open={duplicates !== null} onOpenChange={open => { if (!open) closeDuplicates(); }} title="Duplicate runs" returnFocus={startButton}
      description="These runs already use the same sessions and settings. Open an existing run or start the entire launch again."
      footer={<>
        <Button size="sm" type="button" variant="ghost" disabled={busy} onClick={closeDuplicates}>Cancel</Button>
        <Button size="sm" type="button" disabled={busy} pending={pending === 'override'} onClick={() => {
          if (duplicates) launchRun({ ...duplicates.input, allow_duplicates: true });
        }}>Run all anyway</Button>
      </>}>
      {error && <p role="alert">{error}</p>}
      <ul className="max-h-[50vh] space-y-3 overflow-y-auto">
        {duplicates?.matches.map(match => {
          const href = buildCompareUrl(match.status === 'done'
            ? { view: 'compare', runs: [match.run_id] }
            : { view: 'run', run: match.run_id }, window.location.search);
          return <li key={match.run_id} className="flex flex-wrap items-start justify-between gap-x-3 gap-y-1 border-b pb-2">
            <div className="min-w-0">
              <p className="break-words">{match.engine} · {match.combo_key}</p>
              <p className="text-sm text-muted-foreground"><time dateTime={match.created_at}>{formatDate(match.created_at, { time: true })}</time> · Engine version {match.engine_version}</p>
            </div>
            <div className="flex items-center gap-2">
              <Badge variant="secondary">{match.status}</Badge>
              <a className="underline" href={href} target="_blank" rel="noopener noreferrer">Open</a>
            </div>
          </li>;
        })}
      </ul>
    </AppDialog>
  </section>;
}
