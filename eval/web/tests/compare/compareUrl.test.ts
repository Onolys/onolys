import { expect, it } from 'vitest';
import { buildCompareUrl, parseCompareUrl } from '@/compare/compareUrl';

it('round trips selected runs and line drill-down state', () => {
 const state = { runs: ['r1', 'r2'], view: 'compare' as const, tab: 'lines', codes: { human: 'question', r2: 'empathy' }, session: 's/1', turn: '0', only: 'disagree' };
 const url = buildCompareUrl(state, '?other=keep');
 expect(parseCompareUrl(url)).toEqual(state);
 expect(new URLSearchParams(url).get('other')).toBe('keep');
});

it('recognizes run detail and history, and rejects compare links without runs', () => {
 expect(parseCompareUrl('?runs=r&view=compare&tab=custom')).toMatchObject({runs:['r'], view:'compare', tab:'custom'});
 expect(parseCompareUrl('?run=r&view=compare')).toMatchObject({view:'new'});
 expect(parseCompareUrl('?run=r')).toMatchObject({view:'run', run:'r'});
 expect(parseCompareUrl('?view=history')).toMatchObject({view:'history'});
 expect(parseCompareUrl('?view=bad')).toMatchObject({view:'new'});
});

it('clears Compare navigation when opening a saved run and deduplicates selected runs', () => {
 const base = '?view=compare&tab=more-analysis&runs=a,b&codes=human:q&other=keep';
 expect(buildCompareUrl({run:'r',view:'run'}, base)).toBe('?other=keep&run=r');
 const url = buildCompareUrl({runs:['a','a','b'],view:'compare'}, base);
 expect(parseCompareUrl(url)).toMatchObject({runs:['a','b'],tab:'overview'});
});

it.each(['custom-insights','more-analysis'])('round trips report id %s',tab=>{
 expect(parseCompareUrl(buildCompareUrl({runs:['r'],view:'compare',tab})).tab).toBe(tab);
});

it('keeps a Global view bookmark for the selected session', () => {
 const state = parseCompareUrl('?view=compare&runs=r1,r2&tab=global&session=all');
 expect(state).toEqual({ view: 'compare', runs: ['r1', 'r2'], tab: 'global', session: 'all' });
});

it('keeps unchecked candidates, lane code filters and the original run on a bookmark', () => {
 const state = {
  view: 'compare' as const, runs: ['a', 'c'], candidates: ['a', 'b', 'c'], tab: 'lines',
  origin: 'run' as const, originRun: 'b', codes: { c: 'sr', human: 'cr' },
 };
 const url = buildCompareUrl(state, '?other=keep');
 expect(parseCompareUrl(url)).toEqual(state);
 expect(buildCompareUrl({ view: 'history' }, url)).toBe('?other=keep&view=history');
});

it('keeps run IDs that contain a colon in the lane code filters', () => {
 const state = { view: 'compare' as const, runs: ['a:1', 'b'], tab: 'lines', codes: { 'a:1': 'sr' } };
 expect(parseCompareUrl(buildCompareUrl(state))).toEqual(state);
});
