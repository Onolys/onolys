import { humanLane } from '@/compare/compareApi';
// @vitest-environment jsdom
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react';
import { currentLocation, render } from 'tests/helpers/testRender';
import { buildCompareUrl } from '@/compare/compareUrl';
import { afterEach, expect, it, vi } from 'vitest';
import { createEvalApi } from '@/api';
import { LineView } from '@/compare/LineView';
import { CompareApp } from '@/compare/CompareApp';
import type { CompareLines, CompareTurn, ModelLane } from '@/compare/compareApi';
import hlqcFixture from '../../../backend/tests/compare/__snapshots__/test_goldens/test_session_lines_match_golden[no_labels_hlqc].json';
import linesFixture from 'tests/fixtures/lines.json';
import jevFixture from 'tests/fixtures/miti-jev.json';
import partsFixture from 'tests/fixtures/miti-parts.json';
import { reportFixture } from 'tests/helpers/testReports';
import turnFixture from 'tests/fixtures/turn.json';
afterEach(cleanup);
const cssFile='lineView.css'; // variable so Vite does not rewrite new URL() into an asset URL
const lineCss=readFileSync(resolve(import.meta.dirname,'../../src/compare',cssFile),'utf8');
const testCodes=['affirm','confront','cr','emphasize_autonomy','gi','persuade','persuade_permission','question','seek_collab','sr','none'].map(id=>({id,label:id,definition:''}));
const transcript = (data: CompareLines, id: string) => data.turns.find(turn => turn.id === id)!.text;
function props() {
 const data=structuredClone(linesFixture) as CompareLines, report=reportFixture('overview');
 report.meta.session_labels={...data.session_labels,'uploaded-real-id':'uploaded-real-id'};
 report.meta.header.line_sessions=[{session_id:linesFixture.session_id,matched_lines:5},{session_id:'uploaded-real-id',matched_lines:8}];
 const second={...structuredClone(data),session_id:'uploaded-real-id'} as CompareLines;
 const popup=structuredClone(turnFixture) as CompareTurn;
 popup.turn_id='t5';popup.context=data.turns;popup.text='Saved text.\n  Spaces preserved.';popup.human={codes:['sr'],note:'Human note.'};
 popup.combos[data.combos[0].combo_key]={missing:null,codes:[['sr'],['cr'],['sr']],rationales:[{session_id:data.session_id,combo_key:data.combos[0].combo_key,repeat:1,rationale:'',withheld:true}],agree:{k:2,r:3}};
 const api={...createEvalApi('',vi.fn()),compareReports:vi.fn().mockResolvedValue({evaluation:'miti',tabs:[{id:'overview',title:'Overview'},{id:'more-analysis',title:'More analysis'}],codes:[]}),compareLineTable:vi.fn().mockResolvedValue({rows:[],missing:'human'}),run:vi.fn().mockRejectedValue(new Error('unused')),compareReport:vi.fn(async()=>report),compareLines:vi.fn().mockResolvedValue(data),compareAllLines:vi.fn().mockResolvedValue({sessions:[data,second],unavailable:[]}),compareTurn:vi.fn().mockResolvedValue(popup)};
 return {data,second,report,get meta(){return report.meta;},api,state:{view:'compare' as const,runs:data.run_ids,tab:'lines' as const,session:data.session_id},navigate:vi.fn(),legend:data.combos.map((combo,index)=>({combo,letter:String.fromCharCode(65+index),label:combo.combo_key})),codes:testCodes};
}
it('shows n/a in the human lane header when the session has no quality label', () => {
 const p = props();
 render(<LineView {...p} />);
 expect(screen.getByRole('columnheader', { name: 'Human Quality label: n/a' })).toBeTruthy();
});

it.each([
 ['high', hlqcFixture['syn-01'].body],
 ['low', hlqcFixture['syn-02'].body],
] as const)('shows the HLQC %s quality label without human line codes', (quality, data) => {
 const p = props();
 p.meta.header.line_sessions = Object.values(hlqcFixture).map(({ body }) => ({
  session_id: body.session_id, matched_lines: 0,
 }));
 render(<LineView {...p} data={data as CompareLines} state={{ ...p.state, session: data.session_id }} />);
 expect(screen.getByText(`Quality label: ${quality}`)).toBeTruthy();
 expect(screen.getByText('no line-level output (human)')).toBeTruthy();
 expect(screen.queryByRole('table')).toBeNull();
 expect(screen.queryByLabelText('Human code')).toBeNull();
 const otherSession = hlqcFixture[quality === 'high' ? 'syn-02' : 'syn-01'].body.session_id;
 fireEvent.change(screen.getByLabelText('Session'), { target: { value: otherSession } });
 expect(p.navigate).toHaveBeenCalledWith(expect.objectContaining({ session: otherSession }));
});

it('shows inline reasons in repeat order and toggles them locally without changing the popup', async () => {
 const p=props(), [key,quoteKey]=p.state.runs;
 const lane=p.data.lanes[key] as ModelLane, quoteLane=p.data.lanes[quoteKey] as ModelLane;
 lane.supports_reasons=true;
 lane.repeats=3;
 lane.repeat_indices=[0,1,2];
 lane.reasons={t5:[
  [{code:'sr',rationale:'Reflects the client.',quote:null,withheld:false}],
  [{code:'cr',rationale:'',quote:'Saved evidence',withheld:true}],
  [{code:'sr',rationale:'Restates the goal.',quote:null,withheld:false}],
 ]};
 quoteLane.supports_reasons=false;
 quoteLane.repeats=1;
 quoteLane.repeat_indices=[0];
 quoteLane.reasons={t5:[[{code:'sr',quote:'Verified text'}]]};
 const view=render(<LineView {...p}/>);
 const toggle=screen.getByRole('switch',{name:'Show reasons'});
 expect(toggle.getAttribute('aria-checked')).toBe('true');
 expect(screen.getByText('Reflects the client.')).toBeTruthy();
 expect(screen.getByText('reason withheld')).toBeTruthy();
 expect(screen.getByText('Restates the goal.')).toBeTruthy();
 expect(screen.getByText('"Verified text"')).toBeTruthy();
 fireEvent.click(toggle);
 expect(screen.queryByText(/Reflects the client|reason withheld|Restates the goal|Verified text/)).toBeNull();
 expect(p.navigate).not.toHaveBeenCalled();
 fireEvent.click(screen.getByRole('button',{name:transcript(p.data, 't5')}));
 expect(p.navigate).toHaveBeenLastCalledWith(expect.objectContaining({turn:'t5'}));
 view.rerender(<LineView {...p} state={{...p.state,turn:'t5'}}/>);
 await within(await screen.findByRole('dialog')).findByText('withheld');
});

it('keeps each repeat reason under its own code when a middle repeat has no reason', () => {
 const p=props(), [key]=p.state.runs;
 const lane=p.data.lanes[key] as ModelLane;
 lane.turns.t5=[['sr'],['cr'],['question']];
 lane.reasons.t5=[
  [{code:'sr',rationale:'First reason.',quote:null}],
  [],
  [{code:'question',rationale:'Last reason.',quote:null}],
 ];
 const view=render(<LineView {...p}/>);
 const cell=view.container.querySelector('[data-turn="t5"] td[data-label="A"]')!;
 expect([...cell.querySelectorAll('.line-repeat')].map(repeat=>repeat.textContent)).toEqual([
  'srFirst reason.', 'cr', 'questionLast reason.',
 ]);
});

it('keeps reasons from later saved repeats when the first repeat failed', () => {
 const p=props(), [key]=p.state.runs;
 const lane=p.data.lanes[key] as ModelLane;
 lane.repeat_indices=[1,2];
 lane.reasons={t5:[
  [{code:'sr',rationale:'Evidence from repeat two.',quote:null,withheld:false}],
  [{code:'cr',rationale:'Evidence from repeat three.',quote:null,withheld:false}],
 ]};
 render(<LineView {...p}/>);
 expect(screen.getByText('Evidence from repeat two.')).toBeTruthy();
 expect(screen.getByText('Evidence from repeat three.')).toBeTruthy();
});

it.each(['miti-parts','miti-jev'])('keeps only verified quotes and omits the switch for %s', evaluation => {
 const p=props(), [key,normalKey]=p.state.runs;
 p.data.combos[0].engine=evaluation;
 const lane=p.data.lanes[key] as ModelLane, normalLane=p.data.lanes[normalKey] as ModelLane;
 lane.supports_reasons=false;
 lane.reasons={t5:[[{code:'sr',quote:'Verified text'},{code:'cr',quote:null},{code:'question',quote:''}]]};
 lane.repeats=1;
 lane.repeat_indices=[0];
 normalLane.supports_reasons=true;
 const view=render(<LineView {...p}/>);
 fireEvent.click(screen.getByRole('switch',{name:'Show reasons'}));
 view.rerender(<LineView {...p} state={{...p.state,runs:[key]}}/>);
 expect(screen.queryByRole('switch',{name:'Show reasons'})).toBeNull();
 const row=screen.getByRole('button',{name:transcript(p.data, 't5')}).closest('tr')!;
 const cell=within(row).getAllByRole('cell').at(-1)!;
 expect(within(cell).getByText('"Verified text"')).toBeTruthy();
 expect(within(cell).queryByText(/cr:|question:|reason withheld/)).toBeNull();
});

it.each([['miti-parts', partsFixture], ['miti-jev', jevFixture]])(
 'shows saved %s codes and quotes without reasons in the lane or turn popup', async (_, fixture) => {
 const p = props();
 const data = fixture.lines as CompareLines;
 const popup = fixture.turn as CompareTurn;
 const state = { ...p.state, runs: data.run_ids, session: data.session_id };
 const legend = [{ combo: data.combos[0], letter: 'A', label: data.combos[0].label }];
 p.api.compareTurn.mockResolvedValue(popup);
 const view = render(<LineView {...p} data={data} state={state} legend={legend}/>);

 const trigger = screen.getByRole('button', { name: transcript(data, 't1') });
 const lane = within(trigger.closest('tr')!).getAllByRole('cell').at(-1)!;
 expect(within(lane).getByText('affirm, question')).toBeTruthy();
 expect(within(lane).getByText('"What has helped?"')).toBeTruthy();
 expect(within(lane).getByText('"You have worked hard."')).toBeTruthy();
 expect(within(lane).queryByText(/withheld/)).toBeNull();
 expect(screen.queryByRole('switch', { name: 'Show reasons' })).toBeNull();


 fireEvent.click(trigger);
 expect(p.navigate).toHaveBeenCalledWith({ ...state, turn: 't1' });
 view.rerender(<LineView {...p} data={data} state={{ ...state, turn: 't1' }} legend={legend}/>);
 const dialog = within(await screen.findByRole('dialog'));
 await dialog.findByText('What has helped?', { selector: 'blockquote' });
 expect(dialog.getAllByRole('blockquote').map(quote => quote.textContent)).toEqual([
  'What has helped?', 'You have worked hard.',
 ]);
 expect(dialog.queryAllByText(/withheld/)).toHaveLength(0);
});


it('preserves transcript text and shows a dash for unlabeled, empty and missing lanes', () => {
 const p=props(); humanLane(p.data.lanes).t3=[];
 const view=render(<LineView {...p}/>);
 expect(view.container.querySelector('[data-turn="t2"] [data-human]')?.textContent).toBe('—');
 expect(view.container.querySelector('[data-turn="t3"] [data-human]')?.textContent).toBe('—');
 expect(view.container.querySelector('[data-turn="t5"] [data-transcript]')?.textContent).toBe(p.data.turns[3].text);
 expect(screen.queryByRole('button',{name:'Show global ratings'})).toBeNull();
 expect(p.api.compareTurn).not.toHaveBeenCalled();
 expect(screen.getByRole('option',{name:'uploaded-real-id · 8 matched lines'})).toBeTruthy();
});
it('opens URL popup, preserves rationale and repeats, Escape restores focus',async()=>{
 const p=props();const view=render(<LineView {...p}/>);const trigger=screen.getByRole('button',{name:transcript(p.data, 't5')});trigger.focus();fireEvent.click(trigger);expect(p.navigate).toHaveBeenLastCalledWith(expect.objectContaining({turn:'t5'}));
 view.rerender(<LineView {...p} state={{...p.state,turn:'t5'}}/>);const dialog=await screen.findByRole('dialog');await within(dialog).findByText('withheld');
 expect(dialog.querySelector('[data-graded-line]')?.textContent).toContain(trigger.textContent);expect(within(dialog).queryByText(/repeats agree/)).toBeNull();expect(within(dialog).getByText('Human note.')).toBeTruthy();
 fireEvent.keyDown(dialog,{key:'Escape'});expect(p.navigate).toHaveBeenLastCalledWith(expect.objectContaining({turn:undefined}));view.rerender(<LineView {...p}/>);await waitFor(()=>expect(document.activeElement).toBe(trigger));
});
it('caps lanes at four combo columns with ComboTag headers and has no lane checkboxes or combo select',()=>{
 const p=props(),first=p.data.combos[0],lane=p.data.lanes[first.combo_key];p.data.combos=Array.from({length:4},(_,i)=>({...first,combo_key:`c${i}`}));p.legend=p.data.combos.map((combo,i)=>({combo,letter:String.fromCharCode(65+i),label:combo.combo_key}));for(const combo of p.data.combos)p.data.lanes[combo.combo_key]=structuredClone(lane);
 p.state.runs=p.data.combos.map(combo=>combo.combo_key);
 const view=render(<LineView {...p}/>);const heads=[...view.container.querySelectorAll('thead th')].slice(2);
 expect(heads.map(h=>h.getAttribute('aria-label')??h.querySelector('[role=img]')?.getAttribute('aria-label'))).toEqual(['Combo A','Combo B','Combo C','Combo D']);
 const row=view.container.querySelector('[data-turn="t3"]') as HTMLElement;expect(row.querySelectorAll('td[data-label=A], td[data-label=B], td[data-label=C], td[data-label=D]')).toHaveLength(4);expect(within(row).queryByRole('button',{name:/agree/})).toBeNull();
 expect(screen.queryByRole('group',{name:/Combo lanes/})).toBeNull();expect(screen.queryByLabelText('Combo')).toBeNull();
});
it('uses legend index for ComboTag in headers and popup when selection order differs from the legend',async()=>{
 const p=props(),[a,b]=p.data.combos.map(c=>c.combo_key);const popup=await p.api.compareTurn();popup.combos[b]={missing:null,codes:[['sr']],rationales:[],agree:{k:1,r:1}};
 const state={...p.state,runs:[b,a],turn:'t5'};const view=render(<LineView {...p} state={state}/>);
 const shapeOf=(el:Element)=>el.querySelector('svg')?.getAttribute('data-shape');const colourOf=(el:Element)=>(el as HTMLElement).style.color;
 const ref=(letter:string)=>{const t=view.container.querySelector('.line-view thead [aria-label="Combo '+letter+'"]') as Element;return {shape:shapeOf(t),color:colourOf(t)};};
 const {shape:shapeA,color:colorA}=ref('A'),{shape:shapeB,color:colorB}=ref('B');expect(shapeA).not.toBe(shapeB);expect(colorA).not.toBe(colorB);
 const heads=[...view.container.querySelectorAll('thead [role=img]')];expect(heads.map(h=>h.getAttribute('aria-label'))).toEqual(['Combo B','Combo A']);
 const dialog=await screen.findByRole('dialog');await within(dialog).findByText('Human note.');
 const inDialogB=within(dialog).getByRole('img',{name:'Combo B'}),inDialogA=within(dialog).getByRole('img',{name:'Combo A'});
 expect(shapeOf(inDialogB)).toBe(shapeB);expect(colourOf(inDialogB)).toBe(colorB);expect(shapeOf(inDialogA)).toBe(shapeA);expect(colourOf(inDialogA)).toBe(colorA);

});
it('keeps one code filter per lane and disagreement filters in URL',()=>{
 const p=props(),[key]=p.state.runs;render(<LineView {...p}/>);fireEvent.change(screen.getByLabelText('Human code'),{target:{value:'cr'}});expect(p.navigate).toHaveBeenLastCalledWith(expect.objectContaining({codes:{human:'cr'},turn:undefined}));fireEvent.change(screen.getByLabelText('A code'),{target:{value:'none'}});expect(p.navigate).toHaveBeenLastCalledWith(expect.objectContaining({codes:{[key]:'none'}}));fireEvent.click(screen.getByLabelText('Only disagreements'));expect(p.navigate).toHaveBeenLastCalledWith(expect.objectContaining({only:'disagree'}));
});
it.each(['human','both'])('replaces unavailable %s labels',missing=>{const p=props();p.data.missing=missing;render(<LineView {...p}/>);expect(screen.getByText('no line-level output (human)')).toBeTruthy();expect(screen.queryByRole('button',{name:transcript(p.data, 't5')})).toBeNull();});
it('defaults to the most matched real uploaded session',async()=>{
 const p=props();render(<CompareApp api={p.api} state={{view:'compare',runs:p.state.runs,tab:'lines'}} navigate={p.navigate}/>);await screen.findByRole('button',{name:transcript(p.data, 't5')});expect(p.api.compareLines).toHaveBeenCalledWith([...p.state.runs].sort(),'uploaded-real-id',expect.any(AbortSignal));
});
it('filters none, multi-label human lines and confusion cells against selected prediction repeats',()=>{
 const p=props(),key=p.data.combos[0].combo_key;humanLane(p.data.lanes).t3=[];
 const view=render(<LineView {...p} state={{...p.state,codes:{human:'none'}}}/>);expect(screen.getByRole('button',{name:transcript(p.data, 't3')})).toBeTruthy();expect(screen.queryByRole('button',{name:transcript(p.data, 't2')})).toBeNull();
 view.rerender(<LineView {...p} state={{...p.state,codes:{human:'affirm'}}}/>);expect(screen.getByRole('button',{name:transcript(p.data, 't7')})).toBeTruthy();expect(screen.queryByRole('button',{name:transcript(p.data, 't3')})).toBeNull();
 // t7: human {affirm, cr}; repeats {cr} and {affirm, cr}. Each lane filter only needs that lane to include its code.
 view.rerender(<LineView {...p} state={{...p.state,codes:{human:'affirm',[key]:'cr'}}}/>);expect(screen.getByRole('button',{name:transcript(p.data, 't7')})).toBeTruthy();
 view.rerender(<LineView {...p} state={{...p.state,codes:{human:'cr',[key]:'affirm'}}}/>);expect(screen.getByRole('button',{name:transcript(p.data, 't7')})).toBeTruthy();
 view.rerender(<LineView {...p} state={{...p.state,codes:{human:'gi',[key]:'cr'}}}/>);expect(screen.queryByRole('button',{name:transcript(p.data, 't7')})).toBeNull();
 view.rerender(<LineView {...p} state={{...p.state,codes:{human:'sr',[key]:'cr'},only:'disagree'}}/>);expect(screen.getByRole('button',{name:transcript(p.data, 't5')})).toBeTruthy();expect(screen.queryByRole('button',{name:transcript(p.data, 't7')})).toBeNull();
});
it('shows no human reference in the ordinary session view',()=>{
 const p=props();p.data.has_human=false;render(<LineView {...p}/>);expect(screen.getByText('no human reference')).toBeTruthy();expect(p.api.compareTurn).not.toHaveBeenCalled();
});
it('preserves nonempty popup rationale and verified quote verbatim',async()=>{
 const p=props(),popup=await p.api.compareTurn(),key=p.data.combos[0].combo_key;
 popup.combos[key].rationales=[{session_id:p.data.session_id,combo_key:key,repeat:2,rationale:'Exact reason.\n  whitespace.',withheld:false,quote:'Saved text.',quote_verified:true}];p.api.compareTurn.mockResolvedValue(popup);
 render(<LineView {...p} state={{...p.state,turn:'t5'}}/>);expect(await screen.findByText(/Exact reason/)).toHaveProperty('textContent','Exact reason.\n  whitespace.');expect(screen.getByText('Saved text.',{selector:'blockquote'})).toBeTruthy();
});
it('keeps cancelled, failed and empty turn lanes out of agreement ',()=>{
 const p=props(),first=p.data.combos[0];p.data.combos=Array.from({length:3},(_,i)=>({...first,combo_key:`c${i}`}));p.legend=p.data.combos.map((combo,i)=>({combo,letter:String.fromCharCode(65+i),label:combo.combo_key}));humanLane(p.data.lanes).t3=[];
 for(const combo of p.data.combos)p.data.lanes[combo.combo_key]={missing:null,n:1,repeats:1,repeat_indices:[0],reasons:{},supports_reasons:true,turns:{t3:[[]]}};
 p.data.lanes.c0={missing:null,n:0,repeats:0,repeat_indices:[],reasons:{},supports_reasons:true,turns:{t3:[]}};p.data.lanes.c1={missing:null,n:0,repeats:0,repeat_indices:[],reasons:{},supports_reasons:true,turns:{}};p.data.lanes.c2={missing:null,n:1,repeats:1,repeat_indices:[0],reasons:{},supports_reasons:true,turns:{t3:[]}};
 p.state.runs=p.data.combos.map(combo=>combo.combo_key);
 p.data.excluded=[{session_id:p.data.session_id,combo_key:'c0',reason:'cancelled'},{session_id:p.data.session_id,combo_key:'c1',reason:'failed',failed_code:'provider error'}];
 const view=render(<LineView {...p}/>),row=view.container.querySelector('[data-turn="t3"]') as HTMLElement;
 expect(within(row).getAllByText('—')).toHaveLength(4);
});
it('shows differing-lines chip count for the selected scope',()=>{
 const p=props();const view=render(<LineView {...p}/>);const n=p.data.turns.filter(t=>p.data.disagreement[t.id]).length;
 expect(view.container.querySelector('.line-differing')?.textContent).toBe(`${n} differing ${n===1?'line':'lines'}`);
 view.rerender(<LineView {...p} state={{...p.state,only:'disagree'}}/>);expect(view.container.querySelector('.line-differing')?.textContent).toBe(`${n} differing ${n===1?'line':'lines'}`);
});
it('filters by session and human code through the URL',()=>{
 const p=props();render(<LineView {...p}/>);
 fireEvent.change(screen.getByLabelText('Session'),{target:{value:'uploaded-real-id'}});expect(p.navigate).toHaveBeenLastCalledWith(expect.objectContaining({session:'uploaded-real-id',turn:undefined}));
 fireEvent.change(screen.getByLabelText('Human code'),{target:{value:'sr'}});expect(p.navigate).toHaveBeenLastCalledWith(expect.objectContaining({codes:{human:'sr'}}));
});
it('wraps long unbroken transcript text in a wrapping cell',()=>{
 const p=props();p.data.turns[3].text='x'.repeat(500);const view=render(<LineView {...p}/>);
 const cell=view.container.querySelector('[data-turn="t5"] [data-transcript]') as HTMLElement;expect(cell.textContent).toBe('x'.repeat(500));expect(cell.querySelector('button')?.className).toContain('line-verbatim');
 expect(lineCss).toMatch(/\.line-verbatim[^}]*overflow-wrap:\s*anywhere/);
});
function fourCombos() {
 const p=props(),first=p.data.combos[0],keys=['c0','c1','c2','c3'];
 const combos=keys.map(key=>({...first,combo_key:key}));
 p.state.runs=keys;p.data.combos=combos;p.report.meta.combos=combos;
 return p;
}
it('sends the shared four-combo default selection to the line endpoint',async()=>{
 const p=fourCombos();render(<CompareApp api={p.api} state={{view:'compare',runs:p.state.runs,tab:'lines',session:linesFixture.session_id,only:'disagree'}} navigate={p.navigate}/>);
 await screen.findByLabelText('Session');
 expect(p.api.compareLines).toHaveBeenCalledWith(['c0','c1','c2','c3'],linesFixture.session_id,expect.any(AbortSignal));
});
it('lists sessions by dataset session name, falling back to the id, while option values stay ids',()=>{
 const p=props();render(<LineView {...p}/>);
 const options=Array.from((screen.getByLabelText('Session') as HTMLSelectElement).options);
 expect(options.map(o=>[o.value,o.textContent])).toEqual([['all','All sessions'],[linesFixture.session_id,'syn-01 · 5 matched lines'],['uploaded-real-id','uploaded-real-id · 8 matched lines']]);
});

const allProps=()=>{const p=props();return {...p,state:{...p.state,session:'all'}};};
const allData=(p:ReturnType<typeof props>)=>({sessions:[p.data,p.second],unavailable:[]});
it('All lists lines from every session under a session heading',()=>{
 const p=allProps();render(<LineView {...p} data={allData(p)}/>);
 expect(screen.getAllByRole('table')).toHaveLength(2);expect(screen.getByRole('heading',{name:'syn-01'})).toBeTruthy();expect(screen.getByRole('heading',{name:'uploaded-real-id'})).toBeTruthy();
 expect(screen.getAllByRole('button',{name:transcript(p.data, 't5')})).toHaveLength(2);
 const reason='Synthetic rationale for gi at t11.';
 expect(screen.getAllByText(reason)).toHaveLength(2);
 fireEvent.click(screen.getByRole('switch',{name:'Show reasons'}));
 expect(screen.queryByText(reason)).toBeNull();
 expect((screen.getByLabelText('Session') as HTMLSelectElement).value).toBe('all');expect(screen.getByRole('option',{name:'All sessions'})).toBeTruthy();
});
it('keeps quality labels with their own session in All', () => {
 const p = allProps();
 p.data.gold.quality_label = 'high';
 render(<LineView {...p} data={allData(p)} />);
 const [first, second] = screen.getAllByRole('table');
 expect(within(first).getByRole('columnheader', { name: 'Human Quality label: high' })).toBeTruthy();
 expect(within(second).getByRole('columnheader', { name: 'Human Quality label: n/a' })).toBeTruthy();
});

it.each([true,false])('All shows unavailable sessions alongside available data (%s)', available => {
 const p=allProps();
 const unavailable=[
  {session_id:'changed',reason:'conflict'},
  {session_id:'missing',reason:'not_found'},
 ];
 p.meta.session_labels={...p.meta.session_labels,changed:'Changed source',missing:'Missing source'};
 render(<LineView {...p} data={{sessions:available?[p.data]:[],unavailable}} />);
 expect(screen.getByRole('heading',{name:'Changed source'})).toBeTruthy();
 expect(screen.getByText('The saved inputs changed since this run.')).toBeTruthy();
 expect(screen.getByRole('heading',{name:'Missing source'})).toBeTruthy();
 expect(screen.getByText('Saved lines are unavailable for this session.')).toBeTruthy();
 expect(screen.queryAllByRole('table')).toHaveLength(available?1:0);
});

it('All applies code, prediction and disagreement filters across every session',()=>{
 const p=allProps();const key=p.data.combos[0].combo_key,lane=p.second.lanes[key] as {turns:Record<string,string[][]>};
 lane.turns.t11=[['gi'],['gi']];// session 2 predicts gi on its gi line, so only session 1 has a gi/none mismatch
 const view=render(<LineView {...p} data={allData(p)} state={{...p.state,codes:{human:'gi',[key]:'none'}}}/>);
 expect(view.container.querySelectorAll('[data-turn]')).toHaveLength(1);expect(screen.getByRole('heading',{name:'syn-01'})).toBeTruthy();expect(screen.queryByRole('heading',{name:'uploaded-real-id'})).toBeNull();
 view.rerender(<LineView {...p} data={allData(p)} state={{...p.state,codes:{human:'sr',[key]:'cr'}}}/>);
 expect(screen.getAllByRole('button',{name:transcript(p.data, 't5')})).toHaveLength(2);expect(screen.queryByRole('button',{name:transcript(p.data, 't7')})).toBeNull();
});
it('All popup link carries session and turn in the URL',()=>{
 const p=allProps();render(<LineView {...p} data={allData(p)}/>);
 fireEvent.click(screen.getAllByRole('button',{name:transcript(p.data, 't5')})[1]);
 expect(p.navigate).toHaveBeenLastCalledWith(expect.objectContaining({session:'uploaded-real-id',turn:'t5',tab:'lines'}));
});
it('a confusion-cell jump lands on All and loads every session at once',async()=>{
 const p=props();render(<CompareApp api={p.api} state={{view:'compare',runs:p.state.runs,tab:'lines',session:'all',codes:{human:'sr',[p.data.combos[0].combo_key]:'cr'}}} navigate={p.navigate}/>);
 await screen.findAllByRole('table');expect(p.api.compareAllLines).toHaveBeenCalledWith([...p.state.runs].sort(),expect.any(AbortSignal));expect(p.api.compareLines).not.toHaveBeenCalled();
});

it('keeps the transcript lanes available for report families without agreement by session', async () => {
 const p = props();
 p.api.compareReports.mockResolvedValue({ evaluation: 'miti-parts', tabs: [{ id: 'overview', title: 'Overview' }], codes: [] });
 render(<CompareApp api={p.api} state={p.state} navigate={p.navigate}/>);
 await screen.findByLabelText('Session');
 expect(p.api.compareLines).toHaveBeenCalledWith([...p.state.runs].sort(), p.state.session, expect.any(AbortSignal));
 expect(p.api.compareLineTable).not.toHaveBeenCalled();
 expect(screen.queryByRole('button', { name: 'Agreement by session' })).toBeNull();
});

it('keeps the agreement panel open while navigating from its rows to a session or All', async () => {
 const p = props();
 const agreement = { rows: [p.data.session_id, p.second.session_id, 'all'].map(session_id => ({
  session_id, human: { aligned: 4 }, runs: Object.fromEntries(p.state.runs.map(key => [key, { value: 0.75, aligned: 4 }])),
 })) };
 const api = {
  ...p.api,
  compareLineTable: vi.fn().mockResolvedValue(agreement),
  compareLines: vi.fn(async (_runs: string[], session: string) => session === p.second.session_id ? p.second : p.data),
 };
 const view = render(<CompareApp api={api} state={p.state} navigate={p.navigate}/>);
 await screen.findByLabelText('Session');
 const toggle = await screen.findByRole('button', { name: 'Agreement by session' });
 fireEvent.click(toggle);
 const table = screen.getByRole('table', { name: 'Agreement by session' });
 expect(toggle.compareDocumentPosition(screen.getByLabelText('Session')) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
 expect(within(table).getByRole('link', { name: 'syn-01' }).getAttribute('aria-current')).toBe('true');
 fireEvent.click(within(table).getByRole('link', { name: p.second.session_id }));
 const next = { ...p.state, session: p.second.session_id, turn: undefined };
 expect(currentLocation()).toBe('/' + buildCompareUrl(next));
 view.rerender(<CompareApp api={api} state={next} navigate={p.navigate}/>);
 expect(toggle.getAttribute('aria-expanded')).toBe('true');
 expect(within(table).getByRole('link', { name: p.second.session_id }).getAttribute('aria-current')).toBe('true');
 await screen.findByLabelText('Session');
 expect(api.compareLines).toHaveBeenLastCalledWith([...p.state.runs].sort(), p.second.session_id, expect.any(AbortSignal));
 fireEvent.click(within(table).getByRole('link', { name: 'All' }));
 const all = { ...next, session: 'all' };
 expect(currentLocation()).toBe('/' + buildCompareUrl(all));
 view.rerender(<CompareApp api={api} state={all} navigate={p.navigate}/>);
 await screen.findByRole('heading', { name: 'syn-01' });
 expect(within(table).getByRole('link', { name: 'All' }).getAttribute('aria-current')).toBe('true');
 expect(api.compareAllLines).toHaveBeenCalledWith([...p.state.runs].sort(), expect.any(AbortSignal));
 expect(api.compareLineTable).toHaveBeenCalledExactlyOnceWith([...p.state.runs].sort(), expect.any(AbortSignal));
});

it('tints labeled disagreements without adding text or tinting missing outputs and labels', () => {
 const p=props();
 const [key]=p.state.runs;
 const lane=p.data.lanes[key] as ModelLane;
 delete lane.turns.t7;
 p.data.disagreement.t4=true;
 const view=render(<LineView {...p} state={{...p.state,runs:[key]}}/>);
 const row=(id:string)=>view.container.querySelector(`[data-turn="${id}"]`)!;
 expect(row('t5').classList.contains('ui-row-danger')).toBe(true);
 for (const id of ['t3','t4','t7']) expect(row(id).classList.contains('ui-row-danger')).toBe(false);
 expect(screen.queryByText('Disagrees')).toBeNull();
});

it('gives the transcript row a focusable dialog control and shows the saved context within the coded span', async () => {
 const p = props();
 const turn = (id: string, is_clinician: boolean) => ({ id, is_clinician, speaker: 'saved speaker', text: `Saved ${id}.` });
 const popup = await p.api.compareTurn();
 popup.context = [turn('p1', true), turn('p1b', true), turn('c1', false), turn('p2', true), turn('c2', false), turn('c2b', false), turn('t5', true), turn('reply', false), turn('p3', true), turn('c3', false), turn('p4', true), turn('c4', false)];
 p.data.turns = [...popup.context.slice(0, 7), turn('local-only', true), ...popup.context.slice(7)];
 const view = render(<LineView {...p} />);
 expect(screen.queryByRole('columnheader', { name: /^(Turn|Speaker)$/ })).toBeNull();
 expect(screen.queryByRole('button', { name: 'Show global ratings' })).toBeNull();
 const row = view.container.querySelector('[data-turn="t5"]')!;
 const transcript = within(row as HTMLElement).getByRole('button', { name: 'Saved t5.' });
 fireEvent.click(row);
 expect(p.navigate).toHaveBeenLastCalledWith(expect.objectContaining({ turn: 't5' }));
 transcript.focus();
 expect(document.activeElement).toBe(transcript);
 view.rerender(<LineView {...p} state={{ ...p.state, turn: 't5' }} />);
 const dialog = within(await screen.findByRole('dialog', { name: 'Line details' }));
 await dialog.findByText(/Saved t5/);
 expect(dialog.getByRole('list', { name: 'Conversation context' }).textContent).toBe('P: Saved p1.P: Saved p1b.C: Saved c1.P: Saved p2.C: Saved c2.C: Saved c2b.P: Saved t5.C: Saved reply.P: Saved p3.C: Saved c3.P: Saved p4.C: Saved c4.');
 expect(dialog.getByRole('list', { name: 'Conversation context' }).querySelector('[data-graded-line]')?.textContent).toBe('P: Saved t5.');
 expect(dialog.queryByText(/repeats agree|Turn t5/)).toBeNull();
});

it('filters a bookmarked model pair without human labels and keeps the axes when opening the line', async () => {
 const p = props();
 p.data.has_human = false;
 p.data.gold.utterance_codes = null;
 p.data.missing = 'human';
 const [rowLane, columnLane] = p.state.runs;
 for (const [run, code] of [[rowLane, 'affirm'], [columnLane, 'sr']]) {
  const lane = p.data.lanes[run] as ModelLane;
  lane.missing = null;
  lane.turns = { t5: [[code]] };
 }
 const state = { ...p.state, codes: { [rowLane]: 'affirm', [columnLane]: 'sr' } };
 const view = render(<LineView {...p} state={state} />);
 expect(view.container.querySelector('[data-turn="t5"]')).toBeTruthy();
 expect(view.container.querySelectorAll('[data-turn]')).toHaveLength(1);
 fireEvent.click(view.container.querySelector('[data-turn="t5"]')!);
 expect(p.navigate).toHaveBeenLastCalledWith({ ...state, turn: 't5' });
 view.rerender(<LineView {...p} state={{ ...state, turn: 't5' }} />);
 await waitFor(() => expect(p.api.compareTurn).toHaveBeenCalledWith(state.runs, state.session, 't5', expect.any(AbortSignal), true));
});


it('shows a code filter for the human lane and each selected run, and keeps the differing count', () => {
 const p = props();
 render(<LineView {...p} state={{ ...p.state, codes: { [p.state.runs[0]]: 'sr', [p.state.runs[1]]: 'cr' } }} />);
 expect(screen.getByLabelText('Human code')).toBeTruthy();
 expect(screen.getByLabelText('A code')).toBeTruthy();
 expect(screen.getByLabelText('B code')).toBeTruthy();
 expect(screen.getByLabelText('Only disagreements')).toBeTruthy();
 expect(screen.getByText(/differing lines?/)).toBeTruthy();
 expect(screen.queryByLabelText(/^Rows/)).toBeNull();
});

it('puts plain human and run codes with reasons in separate boxes',async()=>{
 const p=props(); render(<LineView {...p} state={{...p.state,turn:'t5'}}/>);
 const dialog=await screen.findByRole('dialog');
 await within(dialog).findByText('withheld');
 expect(dialog.querySelectorAll('[data-slot="badge"]')).toHaveLength(0);
 const human=within(dialog).getByRole('heading',{name:'Human'}).closest('section')!;
 const run=within(dialog).getByRole('img',{name:'Combo A'}).closest('section')!;
 expect(within(human).getByText('sr')).toBeTruthy();
 expect([...run.querySelectorAll('.line-repeat')].map(repeat=>repeat.textContent)).toEqual(['sr','crwithheld','sr']);
});

it('shows popup source conflicts and aborts in-flight popup requests on unmount', async () => {
 const p=props();
 const {ApiError}=await import('@/api');
 p.api.compareTurn.mockRejectedValueOnce(new ApiError('changed',409,'conflict')).mockImplementationOnce(()=>new Promise(()=>{}));
 const view=render(<LineView {...p} state={{...p.state,turn:'t5'}}/>);
 expect(await screen.findByText('The saved inputs changed since this run.')).toBeTruthy();
 expect(screen.queryByRole('list',{name:'Conversation context'})).toBeNull();
 fireEvent.click(screen.getByRole('button',{name:'Retry'}));
 await waitFor(() => expect(p.api.compareTurn).toHaveBeenCalledTimes(2));
 const signal=p.api.compareTurn.mock.calls[1][3] as AbortSignal;
 view.unmount();
 expect(signal.aborted).toBe(true);
});
