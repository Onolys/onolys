// @vitest-environment jsdom
import { act, cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react';
import { render } from 'tests/helpers/testRender';
import fixture from '../../../fixtures/selection_cases.json';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { NewRun } from '@/new-run/NewRun';
import { createEvalApi, type EvalApi, type Options, type Upload } from '@/api';

afterEach(() => { cleanup(); vi.useRealTimers(); });
const sonnetLow = { models: ['claude'], tiers: ['claude-sonnet-5-5'], efforts: ['low'] };
const createdRun = { run_id: 'run-1', status: 'queued', engine: 'miti', combo_key: 'claude/claude-sonnet-5-5/low' } as const;
const launch = { launch_id: 'launch-1', runs: [createdRun] };
const duplicates = ['done', 'running', 'queued'].map(status => ({
  ...createdRun, run_id: status + '/run', status, created_at: '2026-11-23T10:00:00Z', engine_version: 5,
}));
const options: Options = {
  engines: [
    { id: 'miti', engine: 'miti', label: 'MITI lean (prod)', prod: true, model_kind: 'chat' },
    { id: 'oneshot-single', engine: 'oneshot-single', label: 'One-shot single', prod: false, model_kind: 'chat' },
    { id: 'oneshot-split', engine: 'oneshot-split', label: 'One-shot split', prod: false, model_kind: 'chat' },
    { id: 'miti-jev', engine: 'miti-jev', label: 'MITI Jev', prod: false, model_kind: 'classifier' },
  ],
  models: [
    ...Object.entries(fixture.models).map(([id, tiers]) => ({ id, label: id === 'claude' ? 'Claude' : 'Gemini', kind: 'chat' as const, context_tokens: 1000, max_output_tokens: 100, tiers: Object.entries(tiers).map(([tier, efforts]) => ({ id: tier, efforts, default_effort: 'low' })) })),
    { id: 'typesafe', label: 'TypeSafe', kind: 'classifier', context_tokens: 1000, max_output_tokens: 100, tiers: [{ id: 'jev-1.14.0', efforts: ['none'], default_effort: 'none' }] },
  ],
  defaults: { engines: ['miti'], selection: sonnetLow, label: 'Claude / claude-sonnet-5-5 / low (prod)' },
  tasks: [
    { id: 'coding', label: 'Coding', engines: ['miti', 'oneshot-single', 'oneshot-split', 'miti-jev'], model_kinds: ['chat', 'classifier'] },
    { id: 'clinician_detection', label: 'Clinician detection', engines: [], model_kinds: ['chat', 'classifier'] },
  ],
};
function makeApi(sessionCount = 2) {
  return {
    ...createEvalApi('', vi.fn()),
    me: vi.fn().mockResolvedValue({}),
    options: vi.fn().mockResolvedValue(options),
    datasets: vi.fn().mockResolvedValue({ datasets: [{ dataset_id: 'sample', title: 'Sample dataset', source_media: ['video', 'transcript'], transcript_origin: 'human', labels_summary: 'MITI counts', miti_version: '4.2.1' }], errors: [] }),
    dataset: vi.fn().mockResolvedValue({ dataset_id: 'sample', title: 'Sample dataset', sessions: sessionCount === 2 ? [{ session_id: 's1', title: 'First session' }, { session_id: 's2', title: 'Second session' }] : Array.from({ length: sessionCount }, (_, i) => ({ session_id: i === 0 ? 's1' : `x${i}`, title: i === 0 ? 'First session' : `Session ${i}` })) }),
    datasetPreview: vi.fn(),
    upload: vi.fn().mockResolvedValue({ upload_id: 'plain', status: 'ready', has_gold: false, speakers: [] }),
    getUpload: vi.fn().mockResolvedValue({ upload_id: 'plain', status: 'ready', has_gold: false, speakers: [] }),
    speakers: vi.fn().mockResolvedValue({ upload_id: 'plain', status: 'ready', has_gold: false, speakers: [] }),
    start: vi.fn().mockResolvedValue(launch),
    rerun: vi.fn().mockResolvedValue({ run_id: 'run-2', status: 'queued' }),
  } satisfies EvalApi;
}
async function mount(sessionCount = 2) {
  const api = makeApi(sessionCount); const onLaunchCreated = vi.fn();
  render(<NewRun api={api} onLaunchCreated={onLaunchCreated} />);
  await screen.findByRole('slider');
  return { api, onLaunchCreated };
}
async function uploadMode() {
  const ctx = await mount();
  fireEvent.click(screen.getByLabelText('Upload'));
  await waitFor(() => expect(screen.queryByLabelText('Human score')).toBeNull());
  fireEvent.change(screen.getByLabelText('Change goal'), { target: { value: 'Reduce smoking' } });
  fireEvent.change(screen.getByLabelText('Language'), { target: { value: 'en' } });
  return ctx;
}
function chooseFile(label = 'Session file', name = 'session.txt') {
  fireEvent.change(screen.getByLabelText(label), { target: { files: [new File(['example'], name)] } });
}
const checked = (name: string) => screen.getByLabelText(name).getAttribute('aria-checked') === 'true';
const start = () => screen.getByRole('button', { name: 'Start run' }) as HTMLButtonElement;

describe('new run', () => {
  it('uses the catalog labels for both supported tasks', async () => {
    const api = makeApi();
    const tasks = options.tasks.map(task => ({ ...task, label: task.id === 'coding' ? 'MITI coding' : 'Find the clinician' }));
    api.options.mockResolvedValue({ ...options, tasks });
    render(<NewRun api={api} onLaunchCreated={vi.fn()} />);
    const group = await screen.findByRole('radiogroup', { name: 'Task' });
    expect(await within(group).findByRole('radio', { name: 'MITI coding' })).toBeTruthy();
    expect(within(group).getByRole('radio', { name: 'Find the clinician' })).toBeTruthy();
    expect(within(group).getAllByRole('radio')).toHaveLength(2);
  });
  it('resets a dataset that is unsupported for the new task and only submits supported sessions', async () => {
    const api = makeApi();
    api.datasets.mockResolvedValue({ datasets: [
      { dataset_id: 'coding-only', title: 'Coding only', supported_tasks: ['coding'] },
      { dataset_id: 'sample', title: 'Transcript only', supported_tasks: ['coding', 'clinician_detection'] },
      { dataset_id: 'detection-only', title: 'Detection only', supported_tasks: ['clinician_detection'] },
    ], errors: [] });
    api.dataset.mockImplementation(async (id: string) => ({
      dataset_id: id,
      sessions: id === 'coding-only' ? [{ session_id: 'coding', supported_tasks: ['coding'] }] : [
        { session_id: 'unsupported', supported_tasks: ['coding'] },
        { session_id: 'both', supported_tasks: ['coding', 'clinician_detection'] },
      ],
    }));
    render(<NewRun api={api} onLaunchCreated={vi.fn()} />);
    const picker = await screen.findByLabelText('Choose dataset') as HTMLSelectElement;
    await screen.findByRole('slider');
    expect(picker.value).toBe('coding-only');
    expect(screen.queryByRole('option', { name: /Detection only/ })).toBeNull();

    fireEvent.click(screen.getByLabelText('Clinician detection'));
    await screen.findByRole('slider');
    expect(picker.value).toBe('sample');
    expect(screen.queryByRole('option', { name: /Coding only/ })).toBeNull();
    expect(screen.getByRole('option', { name: /Detection only/ })).toBeTruthy();
    fireEvent.click(start());
    await waitFor(() => expect(api.start).toHaveBeenCalledWith(expect.objectContaining({
      input: { dataset_id: 'sample', session_ids: ['both'] }, task: 'clinician_detection',
    })));
  });
  it('loads a dataset sample only when opened and restores focus on Escape', async () => {
    const { api } = await mount();
    api.datasetPreview.mockResolvedValue({
      recording: { title: 'Recording sample', url: 'https://storage.googleapis.com/signed' },
      transcript: { title: 'Transcript sample', turns: [
        { id: 't3', speaker: 'I', role: 'clinician', text: 'Does this work for you?', truncated: false, codes: ['question'] },
        { id: 't1', speaker: 'II', role: 'client', text: 'I think so.', truncated: false, codes: [] },
        { id: 't2', speaker: 'Speaker 3', role: null, text: 'One more thing', truncated: true, codes: null },
      ] },
    });
    expect(api.datasetPreview).not.toHaveBeenCalled();
    const trigger = screen.getByRole('button', { name: 'Preview dataset' });
    trigger.focus();
    fireEvent.click(trigger);
    const dialog = await screen.findByRole('dialog', { name: 'Sample dataset' });
    const turns = await within(dialog).findAllByRole('listitem');
    expect(turns.map(turn => turn.textContent)).toEqual([
      'P: Does this work for you?', 'C: I think so.', 'Speaker 3: One more thing…',
    ]);
    expect(turns.map(turn => turn.querySelector('strong')?.textContent)).toEqual(['P:', 'C:', 'Speaker 3:']);
    const audio = within(dialog).getByLabelText('Recording sample');
    expect(audio.getAttribute('src')).toBe('https://storage.googleapis.com/signed');
    fireEvent.error(audio);
    expect(within(dialog).getByRole('alert').textContent).toContain('The recording could not be played.');
    expect(api.datasetPreview).toHaveBeenCalledExactlyOnceWith('sample', expect.any(AbortSignal));
    expect(api.start).not.toHaveBeenCalled();
    fireEvent.keyDown(dialog, { key: 'Escape' });
    await waitFor(() => expect(document.activeElement).toBe(trigger));
    expect(screen.queryByRole('dialog')).toBeNull();
  });
  it('explains transcript-only playback when the original dataset has video', async () => {
    const api = makeApi();
    const { datasets } = await api.datasets();
    api.datasets.mockResolvedValue({
      datasets: [{ ...datasets[0], source_page: 'https://example.org/dataset' }], errors: [],
    });
    api.datasetPreview.mockResolvedValue({
      recording: null,
      transcript: { title: 'Transcript sample', turns: [
        { id: 't1', speaker: 'I', role: 'clinician', text: 'Example turn.', truncated: false, codes: null },
      ] },
    });
    render(<NewRun api={api} onLaunchCreated={vi.fn()} />);
    await screen.findByRole('slider');
    fireEvent.click(screen.getByRole('button', { name: 'Preview dataset' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Sample dataset' }));
    expect(await dialog.findByText('Transcript-only preview. No recording is stored in Eval.')).toBeTruthy();
    expect(dialog.getByRole('link', { name: 'Visit original dataset source' }).getAttribute('href')).toBe('https://example.org/dataset');
    expect(dialog.getByText('Example turn.')).toBeTruthy();
  });
  it('shows the shared slow-start notice while choices stay loading', async () => {
    vi.useFakeTimers();
    const api = { ...makeApi(), options: vi.fn(() => new Promise<Options>(() => undefined)) };
    render(<NewRun api={api} onLaunchCreated={vi.fn()} />);
    expect(screen.queryByText(/Starting the server/)).toBeNull();
    await act(async () => { await vi.advanceTimersByTimeAsync(2100); });
    expect(screen.getByText(/Starting the server/)).toBeTruthy();
  });
  it('defaults the session slider to 50 for a large dataset and submits the first 50 in order', async () => {
    const { api } = await mount(200);
    const slider = screen.getByRole('slider') as HTMLInputElement;
    expect(slider.min).toBe('1'); expect(slider.max).toBe('200'); expect(slider.value).toBe('50');
    expect(screen.getByLabelText('Sessions to run: 50 of 200')).toBe(slider);
    fireEvent.click(start());
    await waitFor(() => expect(api.start).toHaveBeenCalled());
    const ids = (api.start as ReturnType<typeof vi.fn>).mock.calls[0][0].input.session_ids;
    expect(ids).toHaveLength(50); expect(ids.slice(0, 3)).toEqual(['s1', 'x1', 'x2']); expect(ids[49]).toBe('x49');
  });
  it('defaults the slider to the total when the dataset has fewer than 50 sessions', async () => {
    await mount(7);
    const slider = screen.getByRole('slider') as HTMLInputElement;
    expect(slider.value).toBe('7'); expect(screen.getByLabelText('Sessions to run: 7 of 7')).toBe(slider);
  });
  it('moving the slider changes the submitted session list', async () => {
    const { api } = await mount(200);
    fireEvent.change(screen.getByRole('slider'), { target: { value: '3' } });
    expect(screen.getByLabelText('Sessions to run: 3 of 200')).toBeTruthy();
    fireEvent.click(start());
    await waitFor(() => expect(api.start).toHaveBeenCalledWith(expect.objectContaining({ input: { dataset_id: 'sample', session_ids: ['s1', 'x1', 'x2'] } })));
  });
  it('shows the original source media line for the selected dataset', async () => {
    await mount();
    expect(screen.getByTestId('dataset-source').querySelectorAll('dt')).toHaveLength(4);
    expect(screen.getByText('Original')).toBeTruthy();
    expect(screen.getByText('Video + transcript')).toBeTruthy();
    expect(screen.getByText('MITI version')).toBeTruthy();
    expect(screen.getByRole('option', { name: 'Sample dataset (Original source: Video + transcript)' })).toBeTruthy();
  });
  it('Task toggle hides engines for clinician detection and launches a detection run', async () => {
    const { api } = await mount();
    expect(screen.getByLabelText('Coding').getAttribute('aria-checked')).toBe('true');
    expect(screen.getByRole('group', { name: 'Engines' })).toBeTruthy();
    fireEvent.click(screen.getByLabelText('Clinician detection'));
    expect(screen.queryByRole('group', { name: 'Engines' })).toBeNull();
    expect(screen.queryByLabelText('MITI lean (prod)')).toBeNull();
    for (const legend of ['Models', 'Tiers', 'Efforts']) expect(screen.getByRole('group', { name: legend })).toBeTruthy();
    expect(screen.getByLabelText('Runs per cell')).toBeTruthy();
    expect(screen.getByLabelText('Dataset').getAttribute('aria-checked')).toBe('true');
    expect(screen.getByText('2 units = 2 sessions x 1 combos x 1 repeats')).toBeTruthy();
    expect(checked('TypeSafe')).toBe(false);
    fireEvent.click(start());
    await waitFor(() => expect(api.start).toHaveBeenCalledWith({ input: { dataset_id: 'sample', session_ids: ['s1', 's2'] }, task: 'clinician_detection', engines: [], selection: sonnetLow, repeats: 1 }));
    fireEvent.click(screen.getByLabelText('Coding'));
    expect(screen.getByLabelText('MITI lean (prod)')).toBeTruthy();
    expect(screen.getByText('2 units = 2 sessions x 1 engines x 1 combos x 1 repeats')).toBeTruthy();
  });
  it('loads configured dataset defaults, all sessions, prod labels and starts with a selection', async () => {
    const { api, onLaunchCreated } = await mount();
    expect(screen.getByLabelText(/Sessions to run: 2 of 2/)).toBeTruthy();
    expect(screen.queryByLabelText('Human score')).toBeNull();
    expect(checked('MITI lean (prod)')).toBe(true);
    expect(checked('Claude')).toBe(true); expect(checked('claude-sonnet-5-5')).toBe(true); expect(checked('low')).toBe(true);
    expect(screen.getByText('2 units = 2 sessions x 1 engines x 1 combos x 1 repeats')).toBeTruthy();
    fireEvent.click(start());
    await waitFor(() => expect(api.start).toHaveBeenCalledWith({ input: { dataset_id: 'sample', session_ids: ['s1', 's2'] }, task: 'coding', engines: ['miti'], selection: sonnetLow, repeats: 1 }));
    expect(onLaunchCreated).toHaveBeenCalledWith(['run-1']);
  });
  it('offers no sharing setting across both input modes', async () => {
    await mount();
    expect(screen.queryByLabelText(/share run/i)).toBeNull();
    fireEvent.click(screen.getByLabelText('Upload'));
    await screen.findByLabelText('Session file');
    expect(screen.queryByLabelText(/share run/i)).toBeNull();
  });
  it('starts from the selected dataset after switching choices', async () => {
    const api = makeApi();
    const other = { dataset_id: 'other', title: 'Other dataset', source_media: ['audio', 'transcript'], transcript_origin: 'human', labels_summary: 'MITI counts', miti_version: '4.2.1' };
    api.datasets.mockResolvedValue({ datasets: [...(await api.datasets()).datasets, other], errors: [] });
    api.dataset.mockImplementation(async (id: string) => ({ dataset_id: id, title: id, sessions: [{ session_id: `${id}-1`, title: 'One' }] }));
    render(<NewRun api={api} onLaunchCreated={vi.fn()} />);
    await screen.findByRole('slider');
    fireEvent.change(screen.getByLabelText('Choose dataset'), { target: { value: 'other' } });
    await waitFor(() => expect(api.dataset).toHaveBeenCalledWith('other'));
    await screen.findByLabelText('Sessions to run: 1 of 1');
    fireEvent.click(start());
    await waitFor(() => expect(api.start).toHaveBeenCalledWith(expect.objectContaining({ input: { dataset_id: 'other', session_ids: ['other-1'] } })));
  });
  it('preselects the CASAA practice dataset and loads its sessions as if picked', async () => {
    const api = makeApi();
    const casaa = { dataset_id: 'casaa-miti-practice', title: 'CASAA MITI 4 coding-training practice sessions (role-plays)', source_media: ['audio', 'transcript'], transcript_origin: 'human', labels_summary: 'MITI counts', miti_version: '4.2.1' };
    api.datasets.mockResolvedValue({ datasets: [(await api.datasets()).datasets[0], casaa], errors: [] });
    api.dataset.mockImplementation(async (id: string) => ({ dataset_id: id, title: id, sessions: [{ session_id: `${id}-1`, title: 'One' }, { session_id: `${id}-2`, title: 'Two' }, { session_id: `${id}-3`, title: 'Three' }] }));
    render(<NewRun api={api} onLaunchCreated={vi.fn()} />);
    await screen.findByLabelText('Sessions to run: 3 of 3');
    expect((screen.getByLabelText('Choose dataset') as HTMLSelectElement).value).toBe('casaa-miti-practice');
    expect(screen.getByRole('option', { name: 'CASAA MITI 4 coding-training practice sessions (role-plays) (Original source: Audio + transcript)' })).toBeTruthy();
    expect(api.dataset).toHaveBeenCalledWith('casaa-miti-practice');
    expect(api.dataset).not.toHaveBeenCalledWith('sample');
    fireEvent.click(start());
    await waitFor(() => expect(api.start).toHaveBeenCalledWith(expect.objectContaining({ input: { dataset_id: 'casaa-miti-practice', session_ids: ['casaa-miti-practice-1', 'casaa-miti-practice-2', 'casaa-miti-practice-3'] } })));
  });
  it('keeps the first dataset selected when the CASAA practice dataset is not listed', async () => {
    await mount();
    expect((screen.getByLabelText('Choose dataset') as HTMLSelectElement).value).toBe('sample');
  });
  it('blocks mixed engine kinds and keeps the chat choices when the classifier is removed', async () => {
    const { api } = await mount();
    const chatModel = screen.getByRole('checkbox', { name: 'Claude' }) as HTMLButtonElement;
    const classifierModel = screen.getByRole('checkbox', { name: 'TypeSafe' }) as HTMLButtonElement;
    const classifierEngine = screen.getByRole('checkbox', { name: 'MITI Jev' });
    expect(chatModel.disabled).toBe(false);
    expect(classifierModel.disabled).toBe(true);

    fireEvent.click(classifierEngine);
    expect(screen.getByText('A chat evaluation and a classifier evaluation cannot use the same model. Start them as separate runs.')).toBeTruthy();
    expect(chatModel.disabled).toBe(true);
    expect(classifierModel.disabled).toBe(true);
    expect(start().disabled).toBe(true);
    fireEvent.submit(start().closest('form')!);
    expect(api.start).not.toHaveBeenCalled();

    fireEvent.click(classifierEngine);
    expect(screen.queryByText(/Start them as separate runs/)).toBeNull();
    expect(checked('Claude')).toBe(true);
    expect(checked('claude-sonnet-5-5')).toBe(true);
    expect(checked('low')).toBe(true);
    expect(start().disabled).toBe(false);
  });
  it('clears incompatible choices when switching kinds and launches with TypeSafe', async () => {
    const { api } = await mount();
    const chatEngine = screen.getByRole('checkbox', { name: 'MITI lean (prod)' });
    const classifierEngine = screen.getByRole('checkbox', { name: 'MITI Jev' });
    const chatModel = screen.getByRole('checkbox', { name: 'Claude' }) as HTMLButtonElement;
    const classifierModel = screen.getByRole('checkbox', { name: 'TypeSafe' }) as HTMLButtonElement;

    fireEvent.click(classifierEngine);
    fireEvent.click(chatEngine);
    expect(chatModel.disabled).toBe(true);
    expect(checked('Claude')).toBe(false);
    expect(screen.queryByLabelText('claude-sonnet-5-5')).toBeNull();
    expect(screen.queryByLabelText('low')).toBeNull();
    expect(classifierModel.disabled).toBe(false);
    expect(start().disabled).toBe(true);

    fireEvent.click(classifierModel);
    fireEvent.click(screen.getByLabelText('jev-1.14.0'));
    fireEvent.click(screen.getByLabelText('none'));
    expect(start().disabled).toBe(false);
    fireEvent.click(start());
    await waitFor(() => expect(api.start).toHaveBeenCalledWith(expect.objectContaining({
      engines: ['miti-jev'],
      selection: { models: ['typesafe'], tiers: ['jev-1.14.0'], efforts: ['none'] },
    })));

    fireEvent.click(chatEngine);
    fireEvent.click(classifierEngine);
    expect(classifierModel.disabled).toBe(true);
    expect(checked('TypeSafe')).toBe(false);
    expect(screen.queryByLabelText('jev-1.14.0')).toBeNull();
    expect(screen.queryByLabelText('none')).toBeNull();
    expect(chatModel.disabled).toBe(false);
    fireEvent.click(chatModel);
    fireEvent.click(screen.getByLabelText('claude-sonnet-5-5'));
    fireEvent.click(screen.getByLabelText('low'));
    expect(start().disabled).toBe(false);
  });
  it('deselecting a model drops its tiers and the efforts only they offered', async () => {
    await mount();
    expect(screen.queryByLabelText('gemini-4-neon')).toBeNull();
    fireEvent.click(screen.getByLabelText('Gemini')); fireEvent.click(screen.getByLabelText('gemini-4-neon'));
    expect(checked('gemini-4-neon')).toBe(true);
    fireEvent.click(screen.getByLabelText('Gemini'));
    expect(screen.queryByLabelText('gemini-4-neon')).toBeNull();
    fireEvent.click(screen.getByLabelText('Gemini'));
    expect(checked('gemini-4-neon')).toBe(false);
  });
  it('effort list is the union of the selected tiers efforts', async () => {
    await mount();
    expect(screen.getAllByRole('checkbox').map(c => c.parentElement?.textContent)).toContain('max');
    fireEvent.click(screen.getByLabelText('Claude')); // no tiers left
    expect(screen.queryByLabelText('max')).toBeNull();
    fireEvent.click(screen.getByLabelText('Gemini')); fireEvent.click(screen.getByLabelText('gemini-4-neon'));
    expect(screen.queryByLabelText('max')).toBeNull(); expect(screen.getByLabelText('high')).toBeTruthy();
    fireEvent.click(screen.getByLabelText('Claude')); fireEvent.click(screen.getByLabelText('claude-haiku-5-5'));
    expect(screen.getByLabelText('max')).toBeTruthy();
    fireEvent.click(screen.getByLabelText('max'));
    fireEvent.click(screen.getByLabelText('claude-haiku-5-5')); // drops max again, effort pruned
    expect(screen.queryByLabelText('max')).toBeNull();
  });
  it('shows the planned count and only runnable combos', async () => {
    await mount();
    fireEvent.click(screen.getByLabelText('Gemini')); fireEvent.click(screen.getByLabelText('gemini-4-neon'));
    fireEvent.click(screen.getByLabelText('low')); fireEvent.click(screen.getByLabelText('max'));
    expect(screen.getByText('2 units = 2 sessions x 1 engines x 1 combos x 1 repeats')).toBeTruthy();
    expect(screen.getByText('Combos (1)')).toBeTruthy();
    expect(screen.getByText('claude/claude-sonnet-5-5/max')).toBeTruthy();
    expect(screen.queryByText(/skipped:|gemini\/gemini-4-neon\/max/)).toBeNull();
    fireEvent.click(screen.getByLabelText('One-shot single'));
    fireEvent.change(screen.getByLabelText('Runs per cell'), { target: { value: '3' } });
    expect(screen.getByText('12 units = 2 sessions x 2 engines x 1 combos x 3 repeats')).toBeTruthy();
  });
  it('disables Start with the server message above 499 units', async () => {
    await mount(250);
    const slider = screen.getByRole('slider');
    fireEvent.click(screen.getByLabelText('One-shot single'));
    fireEvent.change(slider, { target: { value: '250' } });
    expect(screen.getByText('Run has 500 units; the maximum is 499. Remove sessions, combos or repeats.')).toBeTruthy();
    expect(start().disabled).toBe(true);
    fireEvent.change(slider, { target: { value: '249' } });
    expect(screen.queryByText(/the maximum is 499/)).toBeNull();
    expect(start().disabled).toBe(false);
  });
  it('requires a selected engine and a valid combo', async () => {
    await mount();
    fireEvent.click(screen.getByLabelText('low'));
    expect(start().disabled).toBe(true);
    fireEvent.click(screen.getByLabelText('low'));
    expect(start().disabled).toBe(false);
    fireEvent.click(screen.getByLabelText('MITI lean (prod)'));
    expect(start().disabled).toBe(true);
  });
  it('upload defaults omit Human and require a saved ready upload; changing input invalidates it', async () => {
    const { api } = await uploadMode();
    expect(checked('MITI lean (prod)')).toBe(true); expect(start().disabled).toBe(true);
    chooseFile();
    fireEvent.change(screen.getByLabelText('Change goal'), { target: { value: 'Reduce smoking' } });
    fireEvent.change(screen.getByLabelText('Language'), { target: { value: 'en' } });
    fireEvent.click(screen.getByRole('button', { name: 'Prepare upload' }));
    await waitFor(() => expect(start().disabled).toBe(false));
    expect(api.upload).toHaveBeenCalledOnce();
    fireEvent.change(screen.getByLabelText('Change goal'), { target: { value: 'A different goal' } });
    expect(start().disabled).toBe(true);
  });
  it('keeps uploaded gold as a reference without launching a Human engine', async () => {
    const { api } = await uploadMode();
    chooseFile(); chooseFile('Gold file (optional)', 'gold.json');
    expect(screen.queryByLabelText('Human score')).toBeNull();
    api.upload.mockResolvedValueOnce({ upload_id: 'gold', status: 'ready', has_gold: true, speakers: [] });
    fireEvent.click(screen.getByRole('button', { name: 'Prepare upload' }));
    await waitFor(() => expect(start().disabled).toBe(false));
    expect(screen.queryByLabelText('Human score')).toBeNull();
    fireEvent.click(start());
    await waitFor(() => expect(api.start).toHaveBeenCalledWith(expect.objectContaining({ input: { upload_id: 'gold' }, engines: ['miti'] })));
  });
  it('uses actual detected labels and samples for clinician selection before Start', async () => {
    const { api } = await uploadMode(); chooseFile();
    api.upload.mockResolvedValueOnce({ upload_id: 'plain', status: 'awaiting_speakers', has_gold: false, speakers: [{ speaker: 'Actual label', samples: ['An actual sample'] }, { speaker: 'Other label', samples: ['Another sample'] }] } as Upload);
    fireEvent.click(screen.getByRole('button', { name: 'Prepare upload' }));
    expect(await screen.findByText('An actual sample')).toBeTruthy(); expect(start().disabled).toBe(true);
    const confirm = screen.getByRole('button', { name: 'Confirm clinician' }) as HTMLButtonElement;
    expect(confirm.disabled).toBe(true);
    let finish!: (upload: Upload) => void;
    api.speakers.mockImplementationOnce(() => new Promise<Upload>(resolve => { finish = resolve; }));
    fireEvent.click(screen.getByLabelText('Actual label')); fireEvent.click(confirm);
    expect(confirm.getAttribute('aria-busy')).toBe('true');
    finish({ upload_id: 'plain', status: 'ready', has_gold: false, speakers: [] });
    await waitFor(() => expect(api.speakers).toHaveBeenCalledWith('plain', 'Actual label'));
    await waitFor(() => expect(start().disabled).toBe(false));
  });
  it('polls a transcription until speakers are available', async () => {
    const { api } = await uploadMode(); chooseFile('Session file', 'recording.wav');
    api.upload.mockResolvedValueOnce({ upload_id: 'plain', status: 'transcribing', has_gold: false, speakers: [] });
    api.getUpload.mockResolvedValueOnce({ upload_id: 'plain', status: 'awaiting_speakers', has_gold: false, speakers: [{ speaker: 'Detected', samples: ['Sample'] }] } as Upload);
    fireEvent.click(screen.getByRole('button', { name: 'Prepare upload' }));
    expect(await screen.findByText('Transcribing recording…')).toBeTruthy();
    expect(start().disabled).toBe(true);
    expect(await screen.findByLabelText('Detected', {}, { timeout: 5000 })).toBeTruthy();
    expect(api.getUpload).toHaveBeenCalledWith('plain', expect.any(AbortSignal));
  });
  it('shows request failures, allows retry and prevents duplicate upload/start while pending', async () => {
    const { api } = await uploadMode(); chooseFile();
    let resolve!: (upload: Upload) => void;
    api.upload.mockImplementationOnce(() => new Promise<Upload>(r => { resolve = r; }));
    const prepare = screen.getByRole('button', { name: 'Prepare upload' }) as HTMLButtonElement;
    fireEvent.click(prepare); expect(prepare.disabled).toBe(true); fireEvent.click(prepare);
    expect(prepare.getAttribute('aria-busy')).toBe('true');
    expect(start().getAttribute('aria-busy')).toBeNull();
    expect(api.upload).toHaveBeenCalledOnce();
    resolve({ upload_id: 'plain', status: 'ready', has_gold: false, speakers: [] });
    await waitFor(() => expect(start().disabled).toBe(false));
    api.start.mockRejectedValueOnce(new Error('Please retry'));
    fireEvent.click(start());
    expect(await screen.findByRole('alert')).toBeTruthy();
    await waitFor(() => expect(start().disabled).toBe(false));
  });
  it('requires a file, goal, language and a valid optional coded portion', async () => {
    const { api } = await uploadMode();
    const prepare = screen.getByRole('button', { name: 'Prepare upload' }) as HTMLButtonElement;
    expect(prepare.disabled).toBe(true);
    chooseFile();
    fireEvent.change(screen.getByLabelText('Change goal'), { target: { value: '' } });
    expect(prepare.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText('Change goal'), { target: { value: 'Goal' } });
    fireEvent.click(screen.getByLabelText('Override coded portion'));
    expect(prepare.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText('End'), { target: { value: '5' } });
    expect(prepare.disabled).toBe(false);
    fireEvent.click(prepare);
    await waitFor(() => expect(api.upload).toHaveBeenCalledWith(expect.objectContaining({ coded_span: { start_turn: 0, end_turn: 5 } })));
    await waitFor(() => expect(start().disabled).toBe(false));
    fireEvent.click(start());
    await waitFor(() => expect(api.start).toHaveBeenCalledWith(expect.objectContaining({ input: { upload_id: 'plain' }, change_goal: 'Goal', language: 'en', coded_span: { start_turn: 0, end_turn: 5 } })));
  });
  it('shows a failed upload, blocks Start and permits preparing it again', async () => {
    const { api } = await uploadMode(); chooseFile();
    api.upload.mockResolvedValueOnce({ upload_id: 'plain', status: 'failed', has_gold: false, speakers: [], error: { code: 'transcription_failed', message: 'Recording could not be transcribed' } } as Upload);
    fireEvent.click(screen.getByRole('button', { name: 'Prepare upload' }));
    expect(await screen.findByText('Recording could not be transcribed')).toBeTruthy();
    expect(start().disabled).toBe(true);
    fireEvent.click(screen.getByRole('button', { name: 'Try upload again' }));
    await waitFor(() => expect((screen.getByRole('button', { name: 'Prepare upload' }) as HTMLButtonElement).disabled).toBe(false));
  });
  it('does not submit a run twice while Start is pending', async () => {
    const { api, onLaunchCreated } = await mount();
    let resolve!: (run: typeof launch) => void;
    api.start.mockImplementationOnce(() => new Promise(r => { resolve = r; }));
    const button = start(); fireEvent.click(button); fireEvent.click(button);
    expect(button.disabled).toBe(true); expect(api.start).toHaveBeenCalledOnce();
    expect(button.getAttribute('aria-busy')).toBe('true');
    expect(button.querySelector('[data-slot=spinner]')).toBeTruthy();
    resolve(launch);
    await waitFor(() => expect(onLaunchCreated).toHaveBeenCalledOnce());
  });

  it('runs all selected dataset sessions regardless of gold availability', async () => {
    const api = makeApi();
    api.dataset.mockResolvedValue({ dataset_id: 'sample', title: 'Sample dataset', sessions: [{ session_id: 's1', title: 'First session', has_gold: true }, { session_id: 's2', title: 'Second session', has_gold: false }] });
    render(<NewRun api={api} onLaunchCreated={vi.fn()} />);
    await screen.findByText(/Sessions to run: 2 of 2/);
    expect(screen.queryByLabelText('Human score')).toBeNull();
    fireEvent.click(start());
    await waitFor(() => expect(api.start).toHaveBeenCalledWith(expect.objectContaining({ input: { dataset_id: 'sample', session_ids: ['s1', 's2'] }, engines: ['miti'] })));
  });
  it('limits the change goal to 4000 characters with a counter', async () => {
    await uploadMode();
    const goalInput = screen.getByLabelText('Change goal') as HTMLInputElement;
    expect(goalInput.maxLength).toBe(4000);
    expect(screen.getByText('14 / 4000')).toBeTruthy();
  });
  it('offers only server-allowed audio types for the session file', async () => {
    await uploadMode();
    const accept = (screen.getByLabelText('Session file') as HTMLInputElement).accept;
    expect(accept).toContain('.mp3'); expect(accept).toContain('.ogg'); expect(accept).not.toContain('audio/*');
  });
  it('shows Retry (not Reload choices) for a failed prepare and retries the action', async () => {
    const { api } = await uploadMode(); chooseFile();
    api.upload.mockRejectedValueOnce(new Error('Upload too large'));
    fireEvent.click(screen.getByRole('button', { name: 'Prepare upload' }));
    expect(await screen.findByText('Upload too large')).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Reload choices' })).toBeNull();
    let finish!: (upload: Upload) => void;
    api.upload.mockImplementationOnce(() => new Promise<Upload>(resolve => { finish = resolve; }));
    const retry = screen.getByRole('button', { name: 'Retry' });
    fireEvent.click(retry);
    expect(retry.getAttribute('aria-busy')).toBe('true');
    expect(screen.getByRole('button', { name: 'Prepare upload' }).getAttribute('aria-busy')).toBeNull();
    expect(screen.getByRole('button', { name: 'Retry' })).toBe(retry);
    finish({ upload_id: 'plain', status: 'ready', has_gold: false, speakers: [] });
    await waitFor(() => expect(api.upload).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(start().disabled).toBe(false));
  });
  it('keeps polling transcription with backoff after a failed status check and shows a non-blocking error', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { api } = await uploadMode(); chooseFile('Session file', 'recording.wav');
    api.upload.mockResolvedValueOnce({ upload_id: 'plain', status: 'transcribing', has_gold: false, speakers: [] });
    api.getUpload.mockRejectedValueOnce(new Error('net down')).mockRejectedValueOnce(new Error('net down'))
      .mockResolvedValueOnce({ upload_id: 'plain', status: 'awaiting_speakers', has_gold: false, speakers: [{ speaker: 'Detected', samples: ['Sample'] }] } as Upload);
    fireEvent.click(screen.getByRole('button', { name: 'Prepare upload' }));
    await screen.findByText('Transcribing recording…');
    const advance = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
    await advance(3000); expect(api.getUpload).toHaveBeenCalledTimes(1);
    expect(screen.getByText(/Could not check transcription status/)).toBeTruthy();
    expect(screen.getByText('Transcribing recording…')).toBeTruthy();
    await advance(3000); expect(api.getUpload).toHaveBeenCalledTimes(1);
    await advance(3100); expect(api.getUpload).toHaveBeenCalledTimes(2);
    await advance(6000); expect(api.getUpload).toHaveBeenCalledTimes(2);
    await advance(6100); expect(api.getUpload).toHaveBeenCalledTimes(3);
    expect(await screen.findByLabelText('Detected')).toBeTruthy();
    expect(screen.queryByText(/Could not check transcription status/)).toBeNull();
  });
});

it('retries preparation with the same input object so a completed PUT is not repeated', async () => {
  const { api } = await uploadMode(); chooseFile('Session file', 'session.wav');
  api.upload.mockRejectedValueOnce(new Error('completion unavailable'));
  fireEvent.click(screen.getByRole('button', { name: 'Prepare upload' }));
  await screen.findByText('completion unavailable');
  const initial = api.upload.mock.calls[0][0];
  fireEvent.click(screen.getByRole('button', { name: 'Retry' })); await screen.findByText(/Upload ready/);
  expect(api.upload.mock.calls[1][0]).toBe(initial);
});


it('saves optional run details only after explicit submit', async () => {
  const { api } = await mount(12);
  const slider = screen.getByRole('slider') as HTMLInputElement;
  expect(slider.style.getPropertyValue('--range-fill')).toBe('100%');
  fireEvent.change(screen.getByLabelText('Name (optional)'), { target: { value: 'Baseline' } });
  fireEvent.change(screen.getByLabelText('Description (optional)'), { target: { value: 'Compare the same sessions' } });
  expect(api.start).not.toHaveBeenCalled();
  fireEvent.click(start());
  await waitFor(() => expect(api.start).toHaveBeenCalledWith(expect.objectContaining({ name: 'Baseline', description: 'Compare the same sessions' })));
});

async function duplicateLaunch() {
  const fetcher = vi.fn<typeof fetch>()
    .mockResolvedValueOnce(new Response(JSON.stringify({ error: { code: 'conflict', matches: duplicates } }), { status: 409 }))
    .mockResolvedValueOnce(new Response(JSON.stringify({ ...launch, runs: [createdRun, { ...createdRun, run_id: 'run-2' }] })));
  const api = { ...makeApi(), start: createEvalApi('', fetcher).start };
  const onLaunchCreated = vi.fn();
  render(<NewRun api={api} onLaunchCreated={onLaunchCreated} />);
  await waitFor(() => expect(start().disabled).toBe(false));
  fireEvent.change(screen.getByLabelText('Name (optional)'), { target: { value: 'Baseline' } });
  const trigger = start();
  trigger.focus();
  fireEvent.click(trigger);
  const dialog = await screen.findByRole('dialog', { name: 'Duplicate runs' });
  return { dialog, fetcher, onLaunchCreated, trigger };
}

it('links each duplicate to its Compare or run detail view in a new tab and resends the original launch with permission', async () => {
  const { dialog, fetcher, onLaunchCreated } = await duplicateLaunch();
  const links = within(dialog).getAllByRole('link', { name: 'Open' });
  expect(links).toHaveLength(3);
  for (const [index, link] of links.entries()) {
    expect(link.getAttribute('target')).toBe('_blank');
    const query = new URL(link.getAttribute('href')!, window.location.href).searchParams;
    if (index === 0) {
      expect(query.get('view')).toBe('compare');
      expect(query.get('runs')).toBe('done/run');
    } else {
      expect(query.get('view')).toBeNull();
      expect(query.get('run')).toBe(duplicates[index].run_id);
    }
  }
  expect(onLaunchCreated).not.toHaveBeenCalled();
  const override = within(dialog).getByRole('button', { name: 'Run all anyway' });
  fireEvent.click(override);
  expect(screen.getByRole('dialog', { name: 'Duplicate runs' })).toBe(dialog);
  expect(override.getAttribute('aria-busy')).toBe('true');
  expect((within(dialog).getByRole('button', { name: 'Cancel' }) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.keyDown(dialog, { key: 'Escape' });
  expect(screen.getByRole('dialog')).toBe(dialog);
  fireEvent.click(override);
  await waitFor(() => expect(onLaunchCreated).toHaveBeenCalledExactlyOnceWith(['run-1', 'run-2']));
  expect(fetcher).toHaveBeenCalledTimes(2);
  const original = await (fetcher.mock.calls[0][0] as Request).json();
  expect(original).not.toHaveProperty('allow_duplicates');
  const retry = fetcher.mock.calls[1][0] as Request;
  expect(new URL(retry.url).pathname).toBe('/v1/runs');
  expect(await retry.json()).toEqual({ ...original, allow_duplicates: true });
  expect(screen.queryByRole('dialog')).toBeNull();
});

it('cancels the duplicate dialog without another launch and restores focus to Start', async () => {
  const { dialog, fetcher, onLaunchCreated, trigger } = await duplicateLaunch();
  fireEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }));
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  await waitFor(() => expect(document.activeElement).toBe(trigger));
  expect(fetcher).toHaveBeenCalledOnce();
  expect(onLaunchCreated).not.toHaveBeenCalled();
});

describe('NewRun dataset errors banner', () => {
  const good = { dataset_id: 'sample', title: 'Sample dataset', source_media: ['video', 'transcript'], transcript_origin: 'human', labels_summary: 'MITI counts', miti_version: '4.2.1' };
  it('shows no banner when errors is empty', async () => {
    await mount();
    expect(screen.queryByText(/failed to load/i)).toBeNull();
  });
  it('names failing datasets and still renders good ones', async () => {
    const api = makeApi();
    api.datasets.mockResolvedValue({ datasets: [good], errors: [{ dataset_id: 'midas-es', reason: 'ValidationError: bad' }] });
    render(<NewRun api={api} onLaunchCreated={vi.fn()} />);
    expect(await screen.findByText(/midas-es/)).toBeTruthy();
    expect(await screen.findByRole('option', { name: /Sample dataset/ })).toBeTruthy();
  });
});


it('keeps Reload choices pending until the dataset and choices have both settled', async () => {
  const api = makeApi();
  const dataset = await api.dataset('sample');
  let finish!: (value: typeof dataset) => void;
  api.options.mockRejectedValueOnce(new Error('Choices unavailable'));
  api.dataset.mockImplementationOnce(() => Promise.resolve(dataset)).mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
  render(<NewRun api={api} onLaunchCreated={vi.fn()} />);
  await screen.findByRole('slider');
  const button = screen.getByRole('button', { name: 'Reload choices' });
  fireEvent.click(button);
  expect(button.getAttribute('aria-busy')).toBe('true');
  await act(async () => {});
  expect(screen.getByRole('button', { name: 'Reload choices' })).toBe(button);
  await act(async () => finish(dataset));
  expect(screen.queryByRole('button', { name: 'Reload choices' })).toBeNull();
});

it('keeps Reload choices pending while loading a dataset from a recovered catalog', async () => {
  const api = makeApi();
  const dataset = await api.dataset('sample');
  let finish!: (value: typeof dataset) => void;
  api.datasets.mockRejectedValueOnce(new Error('Catalog unavailable'));
  api.dataset.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
  render(<NewRun api={api} onLaunchCreated={vi.fn()} />);
  const button = await screen.findByRole('button', { name: 'Reload choices' });
  fireEvent.click(button);
  await act(async () => {});
  expect(button.getAttribute('aria-busy')).toBe('true');
  expect(screen.queryByRole('slider')).toBeNull();
  await act(async () => finish(dataset));
  expect(screen.queryByRole('button', { name: 'Reload choices' })).toBeNull();
  expect(screen.getByRole('slider')).toBeTruthy();
});
