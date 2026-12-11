import { useInfiniteQuery } from '@tanstack/react-query';
import { apiKey, useQueryRetry } from '../../queries';
import type { CompareTabProps } from '../compareTypes';
import { naText } from '../report/helpers';
import { sessionLabel, type SessionLabels } from '../sessionLabel';
import '../deepDive.css';
import { Button, NOTE, Disclosure } from '@ds';
import { SNIPPET_PAGE_SIZE } from '../../constants';

export type HumanCount={value:number|null;n:number;na:{reason:string}|null};
type Api=CompareTabProps<unknown>['api'];
/** Page through saved notes or model rationales for one code, with a retry for failed requests. */
function ReasoningPanel({code,combo,letter,count,api,runs,labels}:{labels:SessionLabels;code:string;combo?:string;letter:string;count:number|null|undefined;api:Api;runs:string[]}) {
 // Pages stay cached while a code is collapsed, and are keyed by the selected runs so a new selection starts fresh.
 const queryKey=['compare-reasoning',apiKey(api),runs.join(','),code,combo??'human'];
 const reasoning=useInfiniteQuery({
  queryKey,
  initialPageParam:undefined as string|undefined,
  queryFn:({pageParam,signal})=>api.compareReasoning(runs,{code,combo,cursor:pageParam},signal),
  getNextPageParam:last=>last.next_cursor??undefined,
  staleTime:Infinity,
 });
 const pages=reasoning.data?.pages;
 const groups=pages?.flatMap(page=>page.groups.filter(group=>group.code===code))??[];
 const snippets=groups.flatMap(group=>group.snippets).filter(snippet=>snippet.combo_key===combo);
 const notes=groups.flatMap(group=>group.human_notes??[]);
 const cursor:string|null|undefined=pages?(reasoning.hasNextPage?pages[pages.length-1].next_cursor:null):undefined;
 const load=()=>pages?reasoning.fetchNextPage():reasoning.refetch();
 const retry=useQueryRetry(queryKey,{error:reasoning.error,isFetching:reasoning.isFetching,refetch:load});
 const failure=retry.error;
 const error=failure?(failure instanceof Error?failure.message:'Could not load reasoning.'):undefined;
 return <section className="deep-reasoning-panel" aria-label={`${code} ${letter} reasoning`}><h5>{combo?`${letter} · ${count==null?'n/a':count} rationales`:'Human notes'}</h5>
  {!combo&&notes.map((note,index)=><article key={index}><p>{sessionLabel(labels,note.session_id)} · {note.turn_id}</p><p className="deep-verbatim">{note.note===''?'withheld':note.note}</p></article>)}
  {!combo&&cursor===null&&!notes.length&&<p>No gold notes present</p>}
  {snippets.map((snippet,index)=><article key={index}>
   <p>{sessionLabel(labels,snippet.session_id)} · repeat {snippet.repeat}{snippet.turn_id&&` · ${snippet.turn_id}`}</p>
   {(snippet.withheld || snippet.rationale !== '') && <p className="deep-verbatim">{snippet.withheld?'withheld':snippet.rationale}</p>}
   {snippet.quote!==null&&snippet.quote!==undefined&&<blockquote>{snippet.quote}</blockquote>}
   {snippet.evidence?.map((evidence,i)=><blockquote key={i}>{evidence.turn_id}: {evidence.quote}</blockquote>)}
  </article>)}
  {reasoning.isFetching&&!error&&<p role="status">Loading reasoning…</p>}{error&&<p role="alert">{error}</p>}
  {(cursor!==null||error)&&<Button type="button" variant="outline" size="sm" pending={retry.pending} aria-label={error?`Retry reasoning ${code} ${letter}`:cursor===undefined?combo?`Load reasoning ${code} ${letter}`:`Load human notes ${code}`:undefined} onClick={()=>void (error?retry.retry():load())}>{error?'Retry':cursor===undefined?combo?'Load reasoning':'Load human notes':'Load more'}</Button>}
 </section>;
}

/** Reasoning roll-up: collapsed accordion per code (Human count + combo snippets). Panels mount, and fetch, only when a code is expanded. */
export function ReasoningRollup({codes,human,rationaleCounts,combos,letter,api,runs,labels}:{labels:SessionLabels;codes:string[];human:Record<string,HumanCount>;rationaleCounts:Record<string,Record<string,number|null>>;combos:string[];letter:(key:string)=>string;api:Api;runs:string[]}) {
 return <section className="deep-reasoning"><h3 className="deep-section-title">Reasoning roll-up</h3>
  <Disclosure label="Show reasoning roll-up">
   <p className={`${NOTE} mt-2`}>Snippets load when a code is opened, up to {SNIPPET_PAGE_SIZE} per page.</p>
   {codes.map(code=><Disclosure key={code} label={code}><div className="deep-reasoning-columns"><section aria-label={`${code} Human`}><h5>Human</h5><p>Count: {human[code]?.value??naText(human[code]?.na??null)} · n={human[code]?.n??0}</p><ReasoningPanel key={`h-${runs.join(',')}`} code={code} letter="Human" count={undefined} api={api} runs={runs} labels={labels}/></section>{combos.map(key=><ReasoningPanel key={`${key}-${runs.join(',')}`} code={code} combo={key} letter={letter(key)} count={rationaleCounts[code]?.[key]} api={api} runs={runs} labels={labels}/>)}</div></Disclosure>)}
  </Disclosure>
 </section>;
}
