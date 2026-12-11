import { useInfiniteQuery } from '@tanstack/react-query';
import { Button, NOTE, StatusChip, type ChipTone, DataTable, type Column, Disclosure } from '@ds';
import { ComboTag } from '../../ui/ComboTag';
import type { CompareLines } from '../compareApi';
import { apiKey, useQueryRetry } from '../../queries';
import type { CompareTabProps } from '../compareTypes';
import { ErrorNotice, Snippets } from './lineShared';
import '../lineView.css';

/** Distance from the human rating: tone always travels with text (and the chip icon), never colour alone. */
export function ratingChip(value: number | undefined, human: number | undefined): { tone: ChipTone; text: string } {
 if (value === undefined || human === undefined) return { tone: 'muted', text: 'n/a' };
 const off = Math.abs(value - human);
 return off === 0 ? { tone: 'agree', text: 'exact' } : off === 1 ? { tone: 'flagged', text: 'off 1' } : { tone: 'differs', text: 'off 2+' };
}

type RatingsProps = {
 data: CompareLines;
 api: CompareTabProps<CompareLines>['api'];
 selected: string[];
 letter: (key: string) => string;
 index: (key: string) => number;
 supportsReasons: (key: string) => boolean;
};

/** Compare human global ratings with each selected combo's repeats and page through their saved reasons. */
function Ratings({ data, api, selected, letter, index, supportsReasons }: RatingsProps) {
 const keys = JSON.stringify(selected);
 const queryKey = ['compare-global-reasons', apiKey(api), keys, data.session_id];
 const reasons = useInfiniteQuery({
  queryKey,
  initialPageParam: undefined as string | undefined,
  queryFn: ({ pageParam, signal }) => api.compareReasoning(JSON.parse(keys) as string[], { session: data.session_id, kind: 'global', ...(pageParam ? { cursor: pageParam } : {}) }, signal),
  getNextPageParam: last => last.next_cursor ?? undefined,
 });
 const groups = reasons.data?.pages.flatMap(item => item.groups);
 const retry = useQueryRetry(queryKey, { ...reasons, refetch: () => reasons.isFetchNextPageError ? reasons.fetchNextPage() : reasons.refetch() });
 const metrics = Array.from(new Set([...Object.keys(data.globals.human), ...Object.values(data.globals.combos).flatMap(rows => rows.flatMap(row => Object.keys(row)))]));
 const columns: Column<string>[] = [
  { key: 'metric', header: 'Global', value: metric => metric },
  { key: 'human', header: 'Human', value: metric => data.globals.human[metric] ?? 'n/a' },
  ...selected.map((key): Column<string> => ({
   key, header: letter(key), sortable: false,
   value: metric => data.globals.combos[key]?.map(row => row[metric] ?? 'n/a').join(' / ') ?? 'n/a',
   render: metric => {
    const rows = data.globals.combos[key];
    if (!rows?.length) return 'n/a';
    return <span className="line-ratings-cell"><ComboTag index={index(key)} letter={letter(key)} />{rows.map((row, i) => { const chip = ratingChip(row[metric], data.globals.human[metric]); return <StatusChip key={i} tone={chip.tone}>{row[metric] ?? 'n/a'} · {chip.text}</StatusChip>; })}</span>;
   },
  })),
 ];
 const withReasons = metrics.filter(metric => groups?.some(group => group.code === metric && group.snippets.length > 0));
 return <>
  <DataTable rows={metrics} columns={columns} rowKey={metric => metric} ariaLabel="Session global ratings" searchLabel="Search globals" empty="No global ratings saved." />
  <p className={`${NOTE} mt-2`}>How to read: Each chip is one repeat, shown in repeat order, with its distance from the human rating: exact, off 1, or off 2+. Reasons are saved output; evidence quotes are verified by the server.</p>
  {reasons.isFetching && !retry.error && <p role="status">Loading global reasons…</p>}
  {retry.error && <ErrorNotice {...retry} />}
  {withReasons.length > 0 && <Disclosure label="Show reasoning">
   {withReasons.map(metric => <section key={metric}><h4>{metric}</h4>
    {selected.map(key => {
     const snippets = groups?.filter(group => group.code === metric)
      .flatMap(group => group.snippets.filter(snippet => snippet.combo_key === key)) ?? [];
     return snippets.length ? <section key={key}>
      <h5>{letter(key)} · {data.combos.find(combo => combo.combo_key === key)?.label}</h5>
      <Snippets snippets={snippets} showRationale={supportsReasons(key)} />
     </section> : null;
    })}
   </section>)}
  </Disclosure>}
  {reasons.hasNextPage && <Button disabled={reasons.isFetching} pending={reasons.isFetchingNextPage && !retry.error} onClick={() => void reasons.fetchNextPage()}>Load more global reasons</Button>}
 </>;
}

/** Session global ratings, collapsed by default; ratings and reasons are only requested once opened. */
export function SessionRatings(props: RatingsProps) {
 return <section className="line-ratings"><h3>Session globals</h3><Disclosure label="Show global ratings"><Ratings {...props} /></Disclosure></section>;
}
