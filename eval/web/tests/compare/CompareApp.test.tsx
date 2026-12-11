// @vitest-environment jsdom
import { readFileSync } from 'node:fs';
import { act, cleanup, fireEvent, screen, within } from '@testing-library/react';
import { render } from 'tests/helpers/testRender';
import { afterEach, expect, it, vi } from 'vitest';
import { ApiError, createEvalApi, type RunSummary } from '@/api';
import { CompareApp } from '@/compare/CompareApp';
import type { Report, ReportMeta, ReportRow, ReportSection } from '@/compare/report/types';
import { parseCompareUrl } from '@/compare/compareUrl';
import { reportFixture } from 'tests/helpers/testReports';
import { failAll } from 'tests/helpers/testChart';
import linesFixture from 'tests/fixtures/lines.json';
afterEach(cleanup);
const css=readFileSync(`${import.meta.dirname}/../../src/compare/compare.css`,'utf8');
const overview = () => reportFixture('overview');
const runs = overview().meta.run_ids.sort();
const state = (tab = 'overview', selected = runs) => ({ ...parseCompareUrl(`?view=compare&runs=r1&tab=${tab}`), runs: selected });
const withMeta = (patch: (meta: ReportMeta) => void): Report => { const report = overview(); patch(report.meta); return report; };
const discovered = {evaluation:'miti',tabs:[{id:'overview',title:'Overview'},{id:'deep-dive',title:'Deep dive'},{id:'more-analysis',title:'More analysis'}],codes:[]};
const api = () => ({...createEvalApi('',vi.fn()), compareReports:vi.fn().mockResolvedValue(discovered), run:vi.fn().mockRejectedValue(new Error('detail unavailable')), compareReport:vi.fn(async(_r:string[],id:string)=>reportFixture(id==='more-analysis'?'analysis':id as 'overview')), compareLineTable:vi.fn().mockResolvedValue({rows:[],missing:'human'})});
const calls = (client:ReturnType<typeof api>, id:string) => client.compareReport.mock.calls.filter(c=>c[1]===id);
it('renders the task and engine summary with the saved partial progress',async()=>{
 const partial=withMeta(meta=>{meta.header.progress={done_units:11,total_units:15};Object.assign(meta.coverage,{eval_status:'partial',runs_done:3,runs_total:8});meta.session_labels.s1='First interview';meta.excluded=[{session_id:'s1',combo_key:null,reason:'cancelled'}];});
 const client={...api(),compareReport:vi.fn().mockResolvedValue(partial)};
 render(<CompareApp api={client} state={state()} navigate={vi.fn()}/>);
 expect(screen.getByRole('status').textContent).toContain('Loading');
 await screen.findByRole('heading',{name:'Compare runs'});
 expect(screen.getByText('Task')).toBeTruthy();
 expect(screen.getByText('Engine + version')).toBeTruthy();
 expect(screen.getByText(/Partial — 11 of 15 runs done/)).toBeTruthy();
 expect(screen.getByRole('link',{name:'Back to history'}).getAttribute('href')).toBe('/?view=history');
});
it('draws the overview through its report and fetches only that report on load',async()=>{
 const client=api();render(<CompareApp api={client} state={state()} navigate={vi.fn()}/>);
 await screen.findByRole('table',{name:'Ranked combos'});
 expect(client.compareReport).toHaveBeenCalledTimes(1);expect(client.compareReport).toHaveBeenCalledWith(runs,'overview',expect.any(AbortSignal));
});
it('navigates tabs by arrow key, caches completed tabs, and keeps tab errors local with Retry',async()=>{
 const client=api();client.compareReport.mockImplementation(async(_r:string[],id:string)=>{if(id==='deep-dive'&&calls(client,'deep-dive').length===1)throw new Error('deep failed');return reportFixture(id==='more-analysis'?'analysis':id as 'overview');});
 const navigate=vi.fn(); const view=render(<CompareApp api={client} state={state()} navigate={navigate}/>);
 await screen.findByRole('heading',{name:'Compare runs'});
 fireEvent.keyDown(screen.getByRole('tab',{name:'Overview'}),{key:'ArrowRight'});
 expect(navigate).toHaveBeenLastCalledWith(expect.objectContaining({tab:'deep-dive',runs}));
 view.rerender(<CompareApp api={client} state={state('deep-dive')} navigate={navigate}/>);
 expect((await screen.findByRole('alert')).textContent).toContain('deep failed');
 let finish!: (report: ReturnType<typeof reportFixture>) => void;
 client.compareReport.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
 const retry = screen.getByRole('button',{name:'Retry'}) as HTMLButtonElement;
 fireEvent.click(retry);
 await act(async () => {});
 expect(retry.disabled).toBe(true);
 expect(retry.getAttribute('aria-busy')).toBe('true');
 expect(screen.getByRole('button',{name:'Retry'})).toBe(retry);
 await act(async () => finish(reportFixture('overview')));
 expect(screen.queryByRole('alert')).toBeNull(); expect(calls(client,'deep-dive')).toHaveLength(2);
 view.rerender(<CompareApp api={client} state={state('more-analysis')} navigate={navigate}/>);await act(async()=>{});
 view.rerender(<CompareApp api={client} state={state('deep-dive')} navigate={navigate}/>);await act(async()=>{});
 expect(calls(client,'deep-dive')).toHaveLength(2);expect(calls(client,'overview')).toHaveLength(1);expect(client.run).not.toHaveBeenCalled();
});
it.each([[404,'not_found','Run not found'],[409,'invalid_state','No completed runs to compare yet']])('shows HTTP %s %s despite detail failure',async(status,code,text)=>{
 const client={...api(),compareReport:vi.fn().mockRejectedValue(new ApiError('server',Number(status),String(code)))};
 render(<CompareApp api={client} state={state('overview',['r1'])} navigate={vi.fn()}/>);
 expect(await screen.findByText(text)).toBeTruthy(); expect(screen.getByRole('link',{name:status===404?'History':'Back to run'})).toBeTruthy();
});

it('handles a tab-local saved transcript conflict',async()=>{
 const client={...api(),compareLines:vi.fn().mockRejectedValue(new ApiError('conflict',409,'conflict'))};
 const view=render(<CompareApp api={client} state={{...state('lines'),session:linesFixture.session_id}} navigate={vi.fn()}/>);
 expect(await screen.findByText('The saved inputs changed since this run.')).toBeTruthy();
 expect(screen.getByRole('button',{name:'Retry'})).toBeTruthy();
 view.unmount();
});
it('retries a comparison when saved inputs changed',async()=>{
 const client=api();
 client.compareReport.mockRejectedValueOnce(new ApiError('conflict',409,'conflict'));
 render(<CompareApp api={client} state={state()} navigate={vi.fn()}/>);
 expect(await screen.findByText('The saved inputs changed since this run.')).toBeTruthy();
 fireEvent.click(screen.getByRole('button',{name:'Retry'}));
 await screen.findByRole('heading',{name:'Compare runs'});
 expect(client.compareReport).toHaveBeenCalledTimes(2);
});
it('aborts in-flight requests on unmount',async()=>{
 const client={...api(),compareLines:vi.fn(()=>new Promise<never>(()=>{}))};
 const view=render(<CompareApp api={client} state={{...state('lines'),session:linesFixture.session_id}} navigate={vi.fn()}/>);
 await screen.findByRole('status');await act(async()=>{});
 view.unmount();expect((client.compareLines.mock.calls[0] as unknown as [string[],string,AbortSignal])[2].aborted).toBe(true);
});
it('retries an overview failure and uses the report model when saved details omit labels',async()=>{
 const client={...api(),run:vi.fn().mockResolvedValue({input:{dataset_id:'saved',session_ids:['s1']}})};
 client.compareReport.mockRejectedValueOnce(new Error('temporary'));
 render(<CompareApp api={client} state={state()} navigate={vi.fn()}/>);
 expect((await screen.findByRole('alert')).textContent).toContain('temporary');
 fireEvent.click(screen.getByRole('button',{name:'Retry'}));
 const combo = overview().meta.combos[0];
 expect(await screen.findByRole('checkbox',{name:new RegExp(combo.label)})).toBeTruthy();
 expect(client.run).not.toHaveBeenCalled();
});
it('uses saved progress for the cancelled partial badge',async()=>{
 const cancelled_at='2026-11-25T01:00:00Z';
 const partial=withMeta(meta=>{meta.header.progress={done_units:11,total_units:15};Object.assign(meta.coverage,{eval_status:'partial',cancelled_at,runs_done:7,runs_total:10});});
 const client={...api(),compareReport:vi.fn().mockResolvedValue(partial)};
 const view=render(<CompareApp api={client} state={state()} navigate={vi.fn()}/>);
 await screen.findByRole('heading',{name:'Compare runs'});
 const badge=view.container.querySelector('[data-partial-badge]')!;
 expect(badge.textContent).toContain(`Partial — cancelled at ${new Date(cancelled_at).toLocaleString()}, 11 of 15 runs done`);
});
it('rejects malformed report payloads with local Retry and keeps other tabs usable',async()=>{
 const lines=structuredClone(linesFixture);let lineAttempts=0;
 const fetcher=vi.fn(async(input:RequestInfo|URL)=>{
  const path=new URL((input as Request).url,'https://eval').pathname;
  if(path.endsWith('/reports'))return new Response(JSON.stringify(discovered));
  if(path.endsWith('/reports/overview'))return new Response(JSON.stringify(reportFixture('overview')));
  if(path.endsWith('/reports/more-analysis'))return new Response(JSON.stringify(reportFixture('analysis')));
  if(path.endsWith('/line-table'))return new Response(JSON.stringify({rows:[],missing:'human'}));
  if(path.endsWith('/lines'))return new Response(JSON.stringify(++lineAttempts===1?{...lines,globals:{}}:lines));
  if(path.endsWith('/reasoning'))return new Response(JSON.stringify({...lines,groups:[],next_cursor:null}));
  return new Response(JSON.stringify({error:{code:'not_found',message:'Resource not found.'}}),{status:404});
 });
 const client=createEvalApi('https://eval',fetcher),navigate=vi.fn(),lineState={...state('lines'),session:linesFixture.session_id};
 const view=render(<CompareApp api={client} state={lineState} navigate={navigate}/>);
 expect((await screen.findByRole('alert')).textContent).toContain('invalid compare response');expect(screen.getByRole('button',{name:'Retry'})).toBeTruthy();
 view.rerender(<CompareApp api={client} state={state('more-analysis')} navigate={navigate}/>);await screen.findByRole('heading',{name:'More analysis'});expect(screen.queryByRole('alert')).toBeNull();
 view.rerender(<CompareApp api={client} state={lineState} navigate={navigate}/>);await screen.findByRole('button',{name:'Inspect turn t5'});expect(screen.queryByRole('alert')).toBeNull();expect(lineAttempts).toBe(2);
 expect(fetcher.mock.calls.filter(([input])=>(input as Request).url.includes('/reports/overview'))).toHaveLength(1);
});
it('rejects a report whose rows are malformed',async()=>{
 const bad=reportFixture('overview');(bad.sections[0].rows[0] as unknown as {n:string}).n='two';
 const fetcher=vi.fn(async()=>new Response(JSON.stringify(bad)));
 render(<CompareApp api={createEvalApi('https://eval',fetcher)} state={state()} navigate={vi.fn()}/>);
 expect((await screen.findByRole('alert')).textContent).toContain('invalid compare response');
});
it('renders the combo picker once above the tabs on every tab and uses a wrapping tablist',async()=>{
 const client=api();
 const view=render(<CompareApp api={client} state={state()} navigate={vi.fn()}/>);
 await screen.findByRole('heading',{name:'Compare runs'});
 expect(screen.getAllByRole('group',{name:'Runs to compare'})).toHaveLength(1);
 expect(screen.queryByRole('region',{name:'Combo legend'})).toBeNull();
 const picker=screen.getByRole('group',{name:'Runs to compare'}),tablist=screen.getByRole('tablist',{name:'Compare screens'});
 expect(picker.compareDocumentPosition(tablist)&Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
 expect(within(tablist).getAllByRole('tab').map(tab=>tab.textContent)).toEqual(['Overview','Deep dive','More analysis','Line view','Global view']);
 view.rerender(<CompareApp api={client} state={state('deep-dive')} navigate={vi.fn()}/>);await act(async()=>{});
 expect(screen.getAllByRole('group',{name:'Runs to compare'})).toHaveLength(1);
 expect(screen.getByRole('tab',{name:'Deep dive'}).getAttribute('aria-selected')).toBe('true');
 expect(screen.getByRole('tab',{name:'Overview'}).getAttribute('aria-selected')).toBe('false');
 expect(screen.getByRole('tab',{name:'Deep dive'}).getAttribute('aria-controls')).toBe('compare-panel');
 expect(screen.getByRole('tabpanel').getAttribute('aria-labelledby')).toBe('compare-tab-deep-dive');
});

it('offers unvisited finished runs and disables choices with no session shared by the full selection', async () => {
 const [first, second] = runs;
 const summary = (id: string, name: string, sessions: string[], patch: Partial<RunSummary> = {}) => ({
  run_id: id, name, input: { dataset_id: 'saved', session_ids: sessions }, task: 'coding',
  status: 'done', done_units: 1, failed_units: 0, engine: 'miti', engine_version: 5,
  combo: { model: 'example', tier: 'standard', effort: 'low' }, ...patch,
 }) as RunSummary;
 const directory = [
  summary(first, 'First', ['s1', 's2']),
  summary(second, 'Second', ['s1'], { engine: 'oneshot-single', engine_version: 6, repeats: 3 }),
  summary('third', 'Third', ['s2']),
  summary('other-task', 'Other task', ['s1'], { task: 'clinician_detection' }),
  summary('other-source', 'Other source', ['s1'], { input: { dataset_id: 'other', session_ids: ['s1'] } }),
  summary('active', 'Active', ['s1'], { status: 'running' }),
 ];
 const client = {
  ...api(),
  runs: vi.fn().mockResolvedValue({ runs: directory }),
  compareReport: vi.fn(async (ids: string[]) => withMeta(meta => {
   meta.run_ids = ids;
   meta.combos = meta.combos.filter(combo => ids.includes(combo.combo_key));
  })),
 };
 const navigate = vi.fn();
 const view = render(<CompareApp api={client} state={state('overview', [first])} navigate={navigate} />);
 const secondChoice = await screen.findByRole('checkbox', { name: /^Second/ });
 const choice = (name: string) => screen.getByRole('checkbox', { name: new RegExp(`^${name}`) });
 expect(secondChoice).toHaveProperty('disabled', false);
 expect(choice('Third')).toHaveProperty('disabled', false);
 expect(choice('Other task')).toHaveProperty('disabled', true);
 expect(choice('Other source')).toHaveProperty('disabled', true);
 expect(screen.queryByRole('checkbox', { name: /^Active/ })).toBeNull();
 fireEvent.click(secondChoice);
 expect(navigate).toHaveBeenLastCalledWith(expect.objectContaining({ runs: [first, second] }));
 view.rerender(<CompareApp api={client} state={state('overview', [first, second])} navigate={navigate} />);
 expect(choice('Third')).toHaveProperty('disabled', true);
 fireEvent.click(choice('Third'));
 expect(navigate).toHaveBeenCalledTimes(1);
 fireEvent.click(choice('Second'));
 expect(navigate).toHaveBeenLastCalledWith(expect.objectContaining({ runs: [first] }));
});

it('shows the picker chips on every tab',async()=>{
 const client={...api(),compareLines:vi.fn().mockResolvedValue(structuredClone(linesFixture)),compareGlobals:vi.fn().mockResolvedValue({sessions:[]})};
 const view=render(<CompareApp api={client} state={state()} navigate={vi.fn()}/>);
 await screen.findByRole('heading',{name:'Compare runs'});
 for(const tab of ['overview','deep-dive','more-analysis','lines','global']){
  view.rerender(<CompareApp api={client} state={{...state(tab),session:linesFixture.session_id}} navigate={vi.fn()}/>);await act(async()=>{});
  const group=screen.getByRole('group',{name:'Runs to compare'});
  expect(within(group).getAllByRole('checkbox')).toHaveLength(overview().meta.combos.length);
 }
});




it('tabs never scroll horizontally: wrap with no overflow-x',()=>{
 const rule=css.match(/\[role="tablist"\]\s*\{([^}]*)\}/)![1];
 expect(rule).toMatch(/flex-wrap:\s*wrap/);
 expect(rule).not.toMatch(/overflow/);
});

it.each(['click','deep link'])('renders a discovered custom report via %s with the selected runs and drill-down links',async(mode)=>{
 const custom={...overview(),title:'Custom insights'};
 const client={...api(),compareReports:vi.fn().mockResolvedValue({...discovered,tabs:[...discovered.tabs,{id:'custom-insights',title:custom.title}]})};
 client.compareReport.mockImplementation(async(_run,id)=>id==='custom-insights'?custom:reportFixture(id==='more-analysis'?'analysis':id as 'overview'));
 const customState=state('custom-insights');
 const navigate=vi.fn();
 const view=render(<CompareApp api={client} state={mode==='click'?state():customState} navigate={navigate}/>);
 const tab=await screen.findByRole('tab',{name:'Custom insights'});
 if(mode==='click'){
  fireEvent.click(tab);expect(navigate).toHaveBeenLastCalledWith(expect.objectContaining({tab:'custom-insights'}));
  view.rerender(<CompareApp api={client} state={customState} navigate={navigate}/>);
 }
 await screen.findByRole('heading',{name:'Custom insights'});
 expect(tab.getAttribute('aria-selected')).toBe('true');
 expect(client.compareReport).toHaveBeenCalledWith(runs,'custom-insights',expect.any(AbortSignal));
 expect(screen.getByRole('table',{name:'Ranked combos'})).toBeTruthy();
 expect(screen.getAllByRole('link').some(link=>link.getAttribute('href')?.includes('tab=deep-dive'))).toBe(true);
 fireEvent.keyDown(tab,{key:'End'});expect(navigate).toHaveBeenLastCalledWith(expect.objectContaining({tab:'global'}));
});
it('retries report discovery errors with the comparison error handling',async()=>{
 const client=api();client.compareReports.mockRejectedValueOnce(new Error('Discovery failed'));
 render(<CompareApp api={client} state={state()} navigate={vi.fn()}/>);
 expect((await screen.findByRole('alert')).textContent).toContain('Discovery failed');
 fireEvent.click(screen.getByRole('button',{name:'Retry'}));
 await screen.findByRole('tab',{name:'Deep dive'});expect(client.compareReports).toHaveBeenCalledTimes(2);
});

it.each([['deep-dive','Deep dive','deep-dive'],['more-analysis','More analysis','more-analysis']])('opens report-id link %s with its shipped controls',async(id,title,tab)=>{
 const client=api();render(<CompareApp api={client} state={state(id)} navigate={vi.fn()}/>);
 await screen.findByRole('heading',{name:title});
 expect(screen.getByRole('tab',{name:title}).getAttribute('aria-selected')).toBe('true');
 expect(screen.getByRole('tabpanel').getAttribute('aria-labelledby')).toBe(`compare-tab-${tab}`);
 expect(client.compareReport).toHaveBeenCalledWith(runs,id,expect.any(AbortSignal));
});

it('falls back to Overview for an unknown URL tab once discovery resolves',async()=>{
 let finish!:(value:typeof discovered)=>void;
 const client={...api(),compareReports:vi.fn(()=>new Promise<typeof discovered>(resolve=>{finish=resolve;}))};
 render(<CompareApp api={client} state={state('missing-report')} navigate={vi.fn()}/>);
 expect(screen.getByRole('status').textContent).toContain('Loading Compare');
 await act(async()=>finish(discovered));
 expect(screen.getByRole('tab',{name:'Overview'}).getAttribute('aria-selected')).toBe('true');
 expect(screen.getByRole('tabpanel').getAttribute('aria-labelledby')).toBe('compare-tab-overview');
 expect(client.compareReport).toHaveBeenCalledTimes(1);
});

it.each(['deep','more','analysis','report:deep-dive'])('does not recognise old tab id %s',async tab=>{
 const client=api();render(<CompareApp api={client} state={state(tab)} navigate={vi.fn()}/>);
 await screen.findByRole('tab',{name:'Overview'});
 expect(screen.getByRole('tab',{name:'Overview'}).getAttribute('aria-selected')).toBe('true');
 expect(client.compareReport).toHaveBeenCalledTimes(1);
});
it('uses the API tab order without a built-in report order',async()=>{
 const client={...api(),compareReports:vi.fn().mockResolvedValue({...discovered,tabs:[...discovered.tabs].reverse()})};
 render(<CompareApp api={client} state={state()} navigate={vi.fn()}/>);
 await screen.findByRole('tab',{name:'Overview'});
 expect(screen.getAllByRole('tab').map(tab=>tab.textContent)).toEqual(['More analysis','Deep dive','Overview','Line view','Global view']);
});
it('refetches a narrowed cohort, keeps deselected chips and reuses the restored cohort',async()=>{
 const [first,second]=runs;
 const report=overview();
 report.meta.combos=report.meta.combos.map(combo=>({...combo,label:combo.combo_key===first?'same model (engine-v1)':'same model (engine-v2)'}));
 report.meta.pairing=report.meta.header.pairing={paired:1,of:2};
 const narrowed=structuredClone(report);
 narrowed.meta.run_ids=[second];
 narrowed.meta.combos=narrowed.meta.combos.filter(combo=>combo.combo_key===second).map(combo=>({...combo,label:'same model'}));
 narrowed.meta.pairing=narrowed.meta.header.pairing={paired:2,of:2};
 const client={...api(),compareReport:vi.fn(async(ids:string[])=>ids.length===1?narrowed:report)};
 const navigate=vi.fn();
 const view=render(<CompareApp api={client} state={state()} navigate={navigate}/>);
 const group=await screen.findByRole('group',{name:'Runs to compare'});
 const firstChip=()=>within(screen.getByRole('group',{name:'Runs to compare'})).getByRole('checkbox',{name:/same model \(engine-v1\)/});
 const secondChip=()=>within(screen.getByRole('group',{name:'Runs to compare'})).getByRole('checkbox',{name:/same model \(engine-v2\)/});
 expect(within(group).getAllByRole('checkbox').map(chip=>chip.getAttribute('aria-checked'))).toEqual(['true','true']);
 expect(screen.getByText('paired on 1 of 2 sessions')).toBeTruthy();
 expect(screen.getByRole('link',{name:'Back to history'})).toBeTruthy();
 expect(client.run).not.toHaveBeenCalled();
 fireEvent.click(firstChip());
 expect(navigate).toHaveBeenLastCalledWith(expect.objectContaining({runs:[second]}));
 view.rerender(<CompareApp api={client} state={state('overview',[second])} navigate={navigate}/>);
 await screen.findByRole('heading',{name:'Compare - Synthetic lines'});
 expect(client.compareReport).toHaveBeenLastCalledWith([second],'overview',expect.any(AbortSignal));
 expect(screen.queryByText(/paired on/)).toBeNull();
 expect(firstChip().getAttribute('aria-checked')).toBe('false');
 expect(within(group).getByRole('checkbox',{name:/same model$/})).toHaveProperty('disabled',true);
 expect(client.run).toHaveBeenCalledWith(second,expect.any(AbortSignal));
 fireEvent.click(firstChip());
 expect(navigate).toHaveBeenLastCalledWith(expect.objectContaining({runs:[second,first]}));
 view.rerender(<CompareApp api={client} state={state('overview',[second,first])} navigate={navigate}/>);
 expect(await screen.findByText('paired on 1 of 2 sessions')).toBeTruthy();
 expect(secondChip().getAttribute('aria-checked')).toBe('true');
 expect(client.compareReport).toHaveBeenCalledTimes(2);
});

it('renumbers selected duplicate runs in chips and reports while keeping their markers',async()=>{
 const [first,second]=runs;
 const third='eval-lines-2';
 const label=(number:number)=>`same model (engine-v1) · Run ${number}`;
 const reportFor=(ids:string[])=>{
  const report=overview();
  const [combo]=report.meta.combos;
  report.meta.run_ids=ids;
  report.meta.combos=ids.map((id,index)=>({...combo,combo_key:id,label:label(index+1)}));
  const leaderboard=report.sections.find(section=>section.id==='leaderboard')!;
  const rankedRows=leaderboard.rows.filter(row=>row.combo===second);
  leaderboard.rows=ids.flatMap(id=>rankedRows.map(row=>({...row,combo:id})));
  const verdict=report.sections.find(section=>section.id==='verdict')!;
  const winner=label(ids.indexOf(second)+1);
  verdict.rows[0].extra.text=`Lowest Count error: ${winner}.`;
  report.sections=[leaderboard,verdict];
  return report;
 };
 const client={...api(),compareReport:vi.fn(async(ids:string[])=>reportFor(ids))};
 const navigate=vi.fn();
 const original=[first,second,third];
 const view=render(<CompareApp api={client} state={state('overview',original)} navigate={navigate}/>);
 const group=await screen.findByRole('group',{name:'Runs to compare'});
 const choice=(letter:string)=>within(group).getByRole('img',{name:`Combo ${letter}`}).closest('label')!;
 const chip=(letter:string)=>within(choice(letter)).getByRole('checkbox');
 expect(within(choice('A')).getByText(label(1))).toBeTruthy();
 expect(within(choice('B')).getByText(label(2))).toBeTruthy();
 expect(within(choice('C')).getByText(label(3))).toBeTruthy();

 fireEvent.click(chip('A'));
 expect(navigate).toHaveBeenLastCalledWith(expect.objectContaining({runs:[second,third]}));
 view.rerender(<CompareApp api={client} state={navigate.mock.lastCall![0]} navigate={navigate}/>);
 expect(await screen.findByText(`Lowest Count error: ${label(1)}.`)).toBeTruthy();
 expect(screen.getByTitle(`count_error: ${label(1)}`)).toBeTruthy();
 expect(within(choice('B')).getByText(label(1))).toBeTruthy();
 expect(within(choice('C')).getByText(label(2))).toBeTruthy();
 const table=within(screen.getByRole('table',{name:'Ranked combos'}));
 expect(within(table.getByText(label(1)).closest('td')!).getByRole('img',{name:'Combo B'})).toBeTruthy();
 expect(within(table.getByText(label(2)).closest('td')!).getByRole('img',{name:'Combo C'})).toBeTruthy();
 expect(chip('A').getAttribute('aria-checked')).toBe('false');
 expect(within(choice('A')).getByText('same model (engine-v1)')).toBeTruthy();
 expect(within(group).getAllByText(label(1))).toHaveLength(1);

 fireEvent.click(chip('A'));
 expect(navigate).toHaveBeenLastCalledWith(expect.objectContaining({runs:[second,third,first]}));
 view.rerender(<CompareApp api={client} state={navigate.mock.lastCall![0]} navigate={navigate}/>);
 expect(await screen.findByText(`Lowest Count error: ${label(2)}.`)).toBeTruthy();
 expect(chip('A').getAttribute('aria-checked')).toBe('true');
 expect(within(choice('A')).getByText(label(1))).toBeTruthy();
 expect(within(choice('B')).getByText(label(2))).toBeTruthy();
 expect(within(choice('C')).getByText(label(3))).toBeTruthy();
 expect(client.compareReport).toHaveBeenCalledTimes(2);
});

it('replaces a stale line session and turn when the selected runs change the session IDs',async()=>{
 const prior=overview(), next=overview();
 prior.meta.header.line_sessions=[{session_id:'previous-id',matched_lines:2}];
 next.meta.header.line_sessions=[{session_id:'current-id',matched_lines:2}];
 const lines=structuredClone(linesFixture);
 const client={...api(),compareReport:vi.fn(async(ids:string[])=>ids.length===1?next:prior),compareLines:vi.fn().mockResolvedValue(lines),compareTurn:vi.fn()};
 const navigate=vi.fn();
 const view=render(<CompareApp api={client} state={{...state('lines'),session:'previous-id'}} navigate={navigate}/>);
 await screen.findByLabelText('Session');
 view.rerender(<CompareApp api={client} state={{...state('lines',[runs[1]]),session:'previous-id',turn:'t5'}} navigate={navigate}/>);
 await screen.findByRole('heading',{name:'Line view'});
 expect(client.compareLines).toHaveBeenLastCalledWith([runs[1]],'current-id',expect.any(AbortSignal));
 expect(navigate).toHaveBeenLastCalledWith(expect.objectContaining({runs:[runs[1]],session:undefined,turn:undefined}),true);
 expect(client.compareTurn).not.toHaveBeenCalled();
});

it('keeps the displayed interview when removing a run changes the default interview',async()=>{
 const selected=linesFixture.session_id;
 const other='item:other-interview';
 const prior=overview(), next=overview();
 prior.meta.header.line_sessions=[{session_id:selected,matched_lines:5},{session_id:other,matched_lines:2}];
 next.meta.header.line_sessions=[{session_id:selected,matched_lines:5},{session_id:other,matched_lines:8}];
 const client={...api(),compareReport:vi.fn(async(ids:string[])=>ids.length===1?next:prior),compareLines:vi.fn().mockResolvedValue(linesFixture)};
 const navigate=vi.fn();
 const view=render(<CompareApp api={client} state={state('lines')} navigate={navigate}/>);
 await screen.findByLabelText('Session');
 const chips=within(screen.getByRole('group',{name:'Runs to compare'}));
 fireEvent.click(chips.getByRole('checkbox',{name:new RegExp(prior.meta.combos.find(combo=>combo.combo_key===runs[0])!.label)}));
 expect(navigate).toHaveBeenLastCalledWith(expect.objectContaining({runs:[runs[1]],session:selected}));
 view.rerender(<CompareApp api={client} state={navigate.mock.lastCall![0]} navigate={navigate}/>);
 await screen.findByLabelText('Session');
 expect(client.compareLines).toHaveBeenLastCalledWith([runs[1]],selected,expect.any(AbortSignal));
});

it('loads the Global view independently of reports and Line view with the shared session and run selection', async () => {
 const selected = { ...state('global'), session: linesFixture.session_id, globals: 'empathy' };
 const client = {
  ...api(),
  compareGlobals: vi.fn().mockResolvedValue({ sessions: [] }),
  compareLines: vi.fn().mockResolvedValue(linesFixture),
 };
 const navigate = vi.fn();
 const view = render(<CompareApp api={client} state={selected} navigate={navigate} />);
 await screen.findByText('No sessions available');
 expect(screen.getByRole('tab', { name: 'Global view' }).getAttribute('aria-selected')).toBe('true');
 expect(screen.getAllByRole('group', { name: 'Runs to compare' })).toHaveLength(1);
 expect(client.compareGlobals).toHaveBeenCalledWith(runs, selected.session, 'empathy', expect.any(AbortSignal));
 expect(client.compareReport).toHaveBeenCalledTimes(1);
 fireEvent.click(screen.getByRole('tab', { name: 'Line view' }));
 expect(navigate).toHaveBeenLastCalledWith({ ...selected, tab: 'lines' });
 view.rerender(<CompareApp api={client} state={{ ...selected, tab: 'lines' }} navigate={navigate} />);
 await screen.findByLabelText('Session');
 expect(client.compareLines).toHaveBeenCalledWith(runs, selected.session, expect.any(AbortSignal));
 view.rerender(<CompareApp api={client} state={{ ...selected, session: 'all', globals: undefined }} navigate={navigate} />);
 await screen.findByText('No sessions available');
 expect(client.compareGlobals).toHaveBeenLastCalledWith(runs, 'all', 'cct,sst,partnership,empathy', expect.any(AbortSignal));
});

const detectionRow = (row: Partial<ReportRow>): ReportRow => ({
 best: false, extra: {}, item: null, n: 2, na: null, of: 2, repeats: 3, session: null,
 metric: 'detection_item', combo: runs[0], value: null, ...row,
});

function detectionReport() {
 const report = overview();
 const session = 'item:syn-01';
 const unscored = 'item:syn-02';
 report.meta.session_labels[session] = 'First session';
 report.meta.session_labels[unscored] = 'Second session';
 const section = (fields: Pick<ReportSection, 'id' | 'title' | 'chart' | 'rows'> & Partial<ReportSection>): ReportSection => ({
  caption: '', cohort: null, collapsed: false, notes: [], ...fields,
 });
 report.title = 'Clinician detection';
 report.sections = [
  section({
   id: 'leaderboard', title: 'Leaderboard', chart: { use: 'table.ranked', with: { sort: 'clinician_detection_accuracy', order: 'desc' } },
   rows: [
    detectionRow({ metric: 'clinician_detection_accuracy', value: .75 }),
    detectionRow({ metric: 'clinician_detection_accuracy', combo: runs[1], value: .5 }),
   ],
  }),
  section({
   id: 'sessions', title: 'Per session', chart: { use: 'table.detection-session', with: {} }, collapsed: true,
   rows: [
    detectionRow({ session, value: 2, n: 3, of: 3, best: true, extra: { labels: ['clinician', 'client', 'clinician'] } }),
    detectionRow({ session, combo: runs[1], value: 0, extra: { labels: ['client', 'client'] } }),
    detectionRow({ session: unscored, extra: { labels: [] }, na: { reason: 'no scored repeats' } }),
    detectionRow({ session: unscored, combo: runs[1], value: 2 }),
   ],
  }),
  section({
   id: 'session-cost', title: 'Cost by session', chart: { use: 'table.detection-session', with: { cost: true } }, collapsed: true,
   rows: [
    detectionRow({ metric: 'detection_cost', session, value: .000008, of: 0 }),
    detectionRow({ metric: 'detection_cost', session, combo: runs[1], na: { reason: 'no usage recorded' } }),
   ],
  }),
 ];
 return report;
}

function renderDetection(report: Report) {
 const client = {
  ...api(),
  compareReports: vi.fn().mockResolvedValue({ evaluation: 'detection', tabs: [{ id: 'clinician-detection', title: 'Clinician detection' }], codes: [] }),
  compareReport: vi.fn().mockResolvedValue(report),
 };
 render(<CompareApp api={client} state={state('clinician-detection')} navigate={vi.fn()} />);
 return client;
}

it('shows labels and average costs in independently collapsed detection tables', async () => {
 const report = detectionReport();
 const client = renderDetection(report);
 await screen.findByRole('table', { name: 'Ranked combos' });
 expect(screen.queryByRole('tablist')).toBeNull();
 expect(screen.getAllByText('Clinician detection')).toHaveLength(1);
 expect(screen.getByText('75%')).toBeTruthy();
 const sessionToggle = screen.getByRole('button', { name: 'Show per session' });
 const costToggle = screen.getByRole('button', { name: 'Show cost by session' });
 expect(sessionToggle.getAttribute('aria-expanded')).toBe('false');
 expect(costToggle.getAttribute('aria-expanded')).toBe('false');
 expect(screen.queryByRole('table', { name: 'Per session' })).toBeNull();
 expect(screen.queryByRole('table', { name: 'Cost by session' })).toBeNull();

 fireEvent.click(sessionToggle);
 const grid = within(screen.getByRole('table', { name: 'Per session' }));
 expect(grid.getAllByRole('columnheader').map(heading => heading.textContent)).toEqual([
  'Session', 'Human', ...report.meta.combos.map(combo => combo.label),
 ]);
 const row = within(grid.getByRole('row', { name: /First session/ }));
 expect(row.getAllByRole('cell').map(cell => cell.textContent)).toEqual(['clinician', 'clinician, client, clinician', 'client']);
 const unscored = within(grid.getByRole('row', { name: /Second session/ }));
 expect(unscored.getAllByRole('cell').map(cell => cell.textContent)).toEqual(['clinician', 'n/a', 'n/a']);
 expect(screen.queryByRole('table', { name: 'Cost by session' })).toBeNull();

 fireEvent.click(costToggle);
 const costs = within(screen.getByRole('table', { name: 'Cost by session' }));
 expect(costs.queryByRole('columnheader', { name: 'Human' })).toBeNull();
 expect(costs.getByText('$0.000008')).toBeTruthy();
 expect(costs.getByTitle(/no usage recorded/).textContent).toBe('n/a');
 expect(screen.getByRole('table', { name: 'Per session' })).toBeTruthy();
 expect(screen.getAllByRole('button', { name: 'Show data' })).toHaveLength(1);
 expect(client.compareReport).toHaveBeenCalledExactlyOnceWith(runs, 'clinician-detection', expect.any(AbortSignal));
});

it('shows n/a accuracy, cost and failure counts for a failed detection combo', async () => {
 const report = detectionReport();
 const leaderboard = report.sections[0];
 failAll(report, runs[0], 'speakers_not_separated');
 const scored = leaderboard.rows[0];
 leaderboard.rows = [
  { ...scored, value: null, n: 0, na: { reason: 'no scored repeats' } },
  detectionRow({ metric: 'detection_cost', value: .002, session: null }),
  detectionRow({ metric: 'ops_failures', value: 3, extra: { cell: [{ code: 'speakers_not_separated', count: 3 }] } }),
  leaderboard.rows[1],
 ];
 renderDetection(report);
 const table = await screen.findByRole('table', { name: 'Ranked combos' });
 const failed = within(within(table).getByText('failed').closest('tr')!);
 expect(failed.getByText('n/a')).toBeTruthy();
 expect(failed.getByText('no scored repeats')).toBeTruthy();
 expect(failed.getByText('$0.002000')).toBeTruthy();
 expect(failed.getByText('3 × speakers_not_separated')).toBeTruthy();
});
