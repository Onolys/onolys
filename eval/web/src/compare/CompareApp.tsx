import { ApiErrorCode } from '../../../../onolys/web/src/api/errorCodes';
import { useEffect, useRef } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Button } from '@ds';
import { ApiError, type EvalApi } from '../api';
import { errorMessage } from '../ui/errorMessage';
import { apiKey, useQueryRetry } from '../queries';
import type { CompareAllLines, CompareGlobals, CompareLines, Reports } from './compareApi';
import { CODING_TASK, DETECTION_EVALUATION, DETECTION_TASK, GLOBAL_RATING_IDS, HUMAN, LINE_TABLE_EVALUATION } from '../constants';
import type { Report } from './report/types';
import { EvalLink, type CompareNavigate } from './CompareLink';
import { ALL_SESSIONS, modelPairFilter, type CompareUrlState } from './compareUrl';
import { ComboSelector, type RunChoice } from './ComboSelector';
import { failedCombos } from './failedCombos';
import { ComparisonHeader } from './ComparisonHeader';
import { ReportView } from './report/ReportView';
import { GlobalView } from './GlobalView';
import { LineView } from './LineView';
import { changedInputsMessage } from './line/lineShared';
import { comboLetter } from '../ui/chart/theme';
import './compare.css';

type Projection = Report | CompareLines | CompareAllLines | CompareGlobals;
type Cohort = { overview: Report; reports: Reports };
const globals = GLOBAL_RATING_IDS.join(',');

/** Share the discovered tabs and overview for each set of saved runs. */
function cohortOptions(api: EvalApi, runs: string[]) {
 const selected = [...runs].sort();
 return {
  queryKey: ['compare-cohort', apiKey(api), JSON.stringify(selected)],
  queryFn: async ({ signal }: { signal: AbortSignal }): Promise<Cohort> => {
   const reports = await api.compareReports(selected, signal);
   const tab = reports.evaluation === DETECTION_EVALUATION ? reports.tabs[0].id : 'overview';
   const overview = await api.compareReport(selected, tab, signal);
   return { overview, reports };
  },
  staleTime: Infinity,
  retryOnMount: false,
 };
}

/** Explain why the comparison failed and offer a retry when it can be loaded again. */
function Failure({error,runId,retry,pending}:{error:unknown;runId?:string;retry:()=>void;pending:boolean}) {
 if(error instanceof ApiError && error.status===404)return <div role="alert"><p>Run not found</p><EvalLink state={{view:'history'}}>History</EvalLink></div>;
 if(error instanceof ApiError && error.status===409 && error.code===ApiErrorCode.INVALID_STATE)return <div role="alert"><p>No completed runs to compare yet</p>{runId?<EvalLink state={{view:'run',run:runId}}>Back to run</EvalLink>:<EvalLink state={{view:'history'}}>History</EvalLink>}</div>;
 if(error instanceof ApiError && error.status===422 && error.code===ApiErrorCode.INVALID_PARAMETERS)return <div role="alert"><p>Choose finished runs of the same task and source with at least one matching saved session.</p><EvalLink state={{view:'history'}}>History</EvalLink></div>;
 const message=error instanceof ApiError && error.status===409 && error.code===ApiErrorCode.CONFLICT
  ? changedInputsMessage
  : error instanceof Error ? error.message : 'Could not load comparison. Please try again.';
 return <div role="alert"><p>{message}</p><Button pending={pending} onClick={retry}>Retry</Button></div>;
}

/** Keep the run choices and completed requests available while navigating within Compare. */
export function CompareApp({api,state,navigate}:{api:EvalApi;state:CompareUrlState;navigate:CompareNavigate}) {
 const runs=state.runs??[];
 const runsKey=JSON.stringify([...runs].sort());
 const runId=runs.length===1?runs[0]:undefined;
 const candidateIds=state.candidates??runs;
 const tabRefs=useRef<(HTMLButtonElement|null)[]>([]);
 const selected=[...runs].sort();
 const scope=apiKey(api);
 const cohortSource=cohortOptions(api,runs);
 const cohortQuery=useQuery(cohortSource);
 const cohortRetry=useQueryRetry(cohortSource.queryKey,cohortQuery);
 const possible=useQuery({...cohortOptions(api,candidateIds),enabled:candidateIds.length>runs.length});
 const data=cohortQuery.data?.overview;
 const reports=cohortQuery.data?.reports;
 const backRun=state.origin==='history'?undefined:state.originRun??runId;
 // Supplemental run details do not block comparison.
 const runQuery=useQuery({queryKey:['compare-run',scope,runId],queryFn:({signal})=>api.run(runId!,signal),enabled:Boolean(runId),staleTime:Infinity});
 const run=runQuery.data;
 const detection=reports?.evaluation===DETECTION_EVALUATION;
 const home=detection?reports.tabs[0].id:'overview';
 const tabs=[...(reports?.tabs.filter(report=>report.id!=='deep-dive').map(report=>({id:report.id,label:report.title}))??[]),...(detection?[]:[{id:'lines',label:'Session view'},{id:'global',label:'Global view'}])];
 const requestedTab=state.tab??home;
 const tab=data&&!tabs.some(item=>item.id===requestedTab)?home:requestedTab;
 const sessions=data?.meta.header.line_sessions??[];
 const defaultSession=[...sessions].sort((a,b)=>(b.matched_lines??-1)-(a.matched_lines??-1))[0]?.session_id;
 const staleSession=Boolean(data&&state.session&&state.session!==ALL_SESSIONS&&!sessions.some(item=>item.session_id===state.session));
 // A confusion-cell jump has no session and shows all matching lines.
 const filtered=Boolean(state.code&&state.metric&&(state.combo||(state.rowLane&&state.columnLane)));
 const pickedSession=staleSession?undefined:state.session;
 const session=pickedSession??(tab==='global'||filtered?ALL_SESSIONS:defaultSession);
 const activeState={...state,tab,...(staleSession?{session:undefined,turn:undefined}:{})};
 const tabKey=['compare-tab',scope,runsKey,tab,tab==='lines'||tab==='global'?session:null,tab==='lines'&&modelPairFilter(state)];
 const tabQuery=useQuery({
  queryKey:tabKey,
  queryFn:({signal}):Promise<Projection>=>{
   if(tab==='lines'){
    const modelCodes: [true] | []=modelPairFilter(state)?[true]:[];
    return session===ALL_SESSIONS?api.compareAllLines(selected,signal,...modelCodes):api.compareLines(selected,session!,signal,...modelCodes);
   }
   if(tab==='global')return api.compareGlobals(selected,session??ALL_SESSIONS,globals,signal);
   return api.compareReport(selected,tab,signal);
  },
  enabled:tab!==home&&Boolean(data)&&!(tab==='lines'&&!session),
  staleTime:Infinity,retryOnMount:false,
 });
 const tabRetry=useQueryRetry(tabKey,tabQuery);
 const entry=tabQuery.data;
 const showAgreement=tab==='lines'&&reports?.evaluation===LINE_TABLE_EVALUATION;

 useEffect(()=>{
  if(staleSession)navigate({...state,session:undefined,turn:undefined},true);
 },[navigate,staleSession,state]);
 const agreementKey=['compare-agreement',scope,runsKey];
 const agreementQuery=useQuery({queryKey:agreementKey,queryFn:({signal})=>api.compareLineTable(selected,signal),enabled:showAgreement,staleTime:Infinity,retryOnMount:false});
 const agreementRetry=useQueryRetry(agreementKey,agreementQuery);

 const toggleRun=(key:string)=>{
  const next=candidateIds.filter(id=>id===key?!runs.includes(id):runs.includes(id));
  if(!next.length)return;
  const clear=[state.combo,state.rowLane,state.columnLane].some(id=>id&&id!==HUMAN&&!next.includes(id));
  const origin=state.origin??(backRun?'run':'history');
  const originRun=origin==='run'?backRun:undefined;
  navigate({...activeState,runs:next,candidates:candidateIds,origin,originRun,turn:undefined,...(tab==='lines'?{session}:{}),...(clear?{combo:undefined,rowLane:undefined,columnLane:undefined,code:undefined,metric:undefined,only:undefined}:{})});
 };
 const candidateMeta=possible.data?.overview.meta??data?.meta;
 const available=new Map(candidateMeta?.combos.map(combo=>[combo.combo_key,combo]));
 const failures=new Map((candidateMeta?failedCombos(candidateMeta):[]).filter(failure=>failure.all).map(failure=>[failure.combo_key,failure.code]));
 const choices=candidateMeta?candidateIds.map((key,index):RunChoice=>{
  const combo=available.get(key);
  const letter=comboLetter(index);
  return {key,letter,index,legend:combo?{letter,index,combo,label:combo.label}:undefined,failure:failures.get(key)};
 }):[];
 const active=tab===home?data:entry;
 const legend=choices.flatMap(choice=>choice.legend&&runs.includes(choice.key)?[choice.legend]:[]);
 const props={state:tab==='lines'||tab==='global'?{...activeState,session}:activeState,navigate,legend,api};
 const tabFailure=tabRetry.error?<Failure {...tabRetry} runId={backRun}/>:undefined;
 const loadingTab=<p role="status">Loading {tabs.find(item=>item.id===tab)?.label}…</p>;
 const lineView=data&&tab==='lines'&&<LineView {...props} meta={data.meta} codes={reports?.codes??[]}
  data={entry as CompareLines|CompareAllLines|undefined}
  agreement={agreementQuery.data}
  agreementFailure={agreementRetry.error?<Failure {...agreementRetry} runId={backRun}/>:undefined}
  fallback={tabFailure??(session?loadingTab:<p>No sessions available</p>)}/>;

 const globalView=data&&tab==='global'&&<GlobalView {...props} meta={data.meta}
  data={entry as CompareGlobals|undefined} fallback={tabFailure??loadingTab}/>;

 return <section className="compare-app">{data&&<ComparisonHeader key={runsKey} api={api} data={data.meta} run={run?.run_id===runId?run:undefined} runId={runId} origin={state.origin} originRun={state.originRun} task={detection?DETECTION_TASK:CODING_TASK}/>}
 {runQuery.error&&<p role="alert">{errorMessage(runQuery.error)}</p>}
 {choices.length>0&&<ComboSelector choices={choices} selected={runs} onToggle={toggleRun}/>}
 {data?<>
 {tabs.length>1&&<div role="tablist" aria-label="Compare screens">{tabs.map((item,index)=><Button key={item.id} ref={node=>{tabRefs.current[index]=node;}} type="button" role="tab" variant={tab===item.id?'default':'secondary'} id={`compare-tab-${item.id}`} aria-selected={tab===item.id} aria-controls="compare-panel" tabIndex={tab===item.id?0:-1} onClick={()=>navigate({...activeState,tab:item.id})} onKeyDown={event=>{
  let next:number;if(event.key==='ArrowRight')next=(index+1)%tabs.length;else if(event.key==='ArrowLeft')next=(index+tabs.length-1)%tabs.length;else if(event.key==='Home')next=0;else if(event.key==='End')next=tabs.length-1;else return;
  event.preventDefault();tabRefs.current[next]?.focus();navigate({...activeState,tab:tabs[next].id});
 }}>{item.label}</Button>)}</div>}
 <div role={tabs.length>1?'tabpanel':undefined} id="compare-panel" aria-labelledby={tabs.length>1?`compare-tab-${tab}`:undefined} tabIndex={tabs.length>1?0:undefined}>{lineView||globalView||tabFailure||(!active?loadingTab:<ReportView key={tab} report={active as Report} legend={legend} linked={!detection} showTitle={!detection} state={activeState} navigate={navigate}/>)}</div></>:cohortRetry.error?<Failure {...cohortRetry} runId={backRun}/>:<p role="status">Loading Compare…</p>}</section>;
}
