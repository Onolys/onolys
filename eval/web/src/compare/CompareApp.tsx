import { ApiErrorCode } from '../../../../onolys/web/src/api/errorCodes';
import { useEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Button } from '@ds';
import { ApiError, type EvalApi, type RunSummary } from '../api';
import { errorMessage } from '../ui/errorMessage';
import { apiKey, runDirectoryKey, useQueryRetry } from '../queries';
import type { CompareAllLines, CompareGlobals, CompareLines, Reports } from './compareApi';
import { CODING_TASK, DETECTION_EVALUATION, DETECTION_TASK, LINE_TABLE_EVALUATION } from '../constants';
import type { Report } from './report/types';
import { EvalLink, type CompareNavigate } from './CompareLink';
import type { ComboLegendEntry } from './compareTypes';
import { ALL_SESSIONS, type CompareUrlState } from './compareUrl';
import { ComboSelector, type RunChoice } from './ComboSelector';
import { failedCombos, type FailedCombo } from './failedCombos';
import { ComparisonHeader } from './ComparisonHeader';
import { DeepDive } from './DeepDive';
import { ReportView } from './report/ReportView';
import { CodeLegend } from './CodeLegend';
import { GlobalView, selectedGlobals } from './GlobalView';
import { LineView } from './LineView';
import { changedInputsMessage } from './line/lineShared';
import { comboLetter } from '../ui/chart/theme';
import { comparisonIssue } from './eligibility';
import { canCompareRun, runName } from '../run/RunStatus';
import { engineVersionLabel } from '../run/engineVersion';
import './compare.css';

type Projection = Report | CompareLines | CompareAllLines | CompareGlobals;
type Cohort = { overview: Report; reports: Reports };
type Candidate = { legend: ComboLegendEntry; failure?: FailedCombo };

/** Distinguish similarly named runs using their saved experiment settings. */
function choiceLabel(run: RunSummary) {
 const model = [run.combo.model, run.combo.tier, run.combo.effort].filter(Boolean).join('/');
 return `${runName(run)} · ${model} · ${run.engine} · ${engineVersionLabel(run.engine_version)}`;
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
 const [candidateState,setCandidateState]=useState<{source?:Cohort;candidates:Candidate[]}>({candidates:[]});
 const tabRefs=useRef<(HTMLButtonElement|null)[]>([]);
 const selected=JSON.parse(runsKey) as string[];
 const scope=apiKey(api);
 const cohortKey=['compare-cohort',scope,runsKey];
 const cohortQuery=useQuery({
  queryKey:cohortKey,
  queryFn:async({signal})=>{
   // Detection runs have one tab and no overview; every other cohort opens on the overview.
   const reports=await api.compareReports(selected,signal);
   const overview=await api.compareReport(selected,reports.evaluation===DETECTION_EVALUATION?reports.tabs[0].id:'overview',signal);
   return {overview,reports} as Cohort;
  },
  staleTime:Infinity,retryOnMount:false,
 });
 const directoryQuery=useQuery({queryKey:runDirectoryKey(api),queryFn:({signal})=>api.runs(signal)});
 const cohortRetry=useQueryRetry(cohortKey,cohortQuery);
 const cohort=cohortQuery.data;
 const data=cohort?.overview;
 const reports=cohort?.reports;
 // Keep assigned chart markers stable as runs are added and removed.
 if(cohort&&candidateState.source!==cohort){
  const failures=new Map(failedCombos(cohort.overview.meta).filter(failure=>failure.all).map(failure=>[failure.combo_key,failure]));
  const next=[...candidateState.candidates];
  for(const combo of cohort.overview.meta.combos){
   if(!next.some(item=>item.legend.combo.combo_key===combo.combo_key))next.push({legend:{letter:comboLetter(next.length),index:next.length,combo,label:combo.label},failure:failures.get(combo.combo_key)});
  }
  setCandidateState({source:cohort,candidates:next});
 }
 const candidates=candidateState.candidates;
 // Supplemental run details do not block comparison.
 const runQuery=useQuery({queryKey:['compare-run',scope,runId],queryFn:({signal})=>api.run(runId!,signal),enabled:Boolean(runId),staleTime:Infinity});
 const run=runQuery.data;
 const detection=reports?.evaluation===DETECTION_EVALUATION;
 const home=detection?reports.tabs[0].id:'overview';
 const tabs=[...(reports?.tabs.map(report=>({id:report.id,label:report.title}))??[]),...(detection?[]:[{id:'lines',label:'Line view'},{id:'global',label:'Global view'}])];
 const requestedTab=state.tab??home;
 const tab=data&&!tabs.some(item=>item.id===requestedTab)?home:requestedTab;
 const sessions=data?.meta.header.line_sessions??[];
 const defaultSession=[...sessions].sort((a,b)=>(b.matched_lines??-1)-(a.matched_lines??-1))[0]?.session_id;
 const staleSession=Boolean(data&&state.session&&state.session!==ALL_SESSIONS&&!sessions.some(item=>item.session_id===state.session));
 // A confusion-cell jump has no session and shows all matching lines.
 const filtered=Boolean(state.code&&state.metric&&state.combo);
 const pickedSession=staleSession?undefined:state.session;
 const session=pickedSession??(tab==='global'||filtered?ALL_SESSIONS:defaultSession);
 const globals=tab==='global'?selectedGlobals(state.globals).join(','):undefined;
 const activeState={...state,tab,...(staleSession?{session:undefined,turn:undefined}:{})};
 const tabKey=['compare-tab',scope,runsKey,tab,tab==='lines'||tab==='global'?session:null,globals];
 const tabQuery=useQuery({
  queryKey:tabKey,
  queryFn:({signal}):Promise<Projection>=>{
   if(tab==='lines')return session===ALL_SESSIONS?api.compareAllLines(selected,signal):api.compareLines(selected,session!,signal);
   if(tab==='global')return api.compareGlobals(selected,session??ALL_SESSIONS,globals!,signal);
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

 const changeRuns=(next:string[])=>{
  const clear=state.combo&&!next.includes(state.combo);
  navigate({...activeState,runs:next,turn:undefined,...(tab==='lines'?{session}:{}),...(clear?{combo:undefined,code:undefined,metric:undefined,only:undefined}:{})});
 };
 const cohortCombos=new Map(data?.meta.combos.map(combo=>[combo.combo_key,combo]));
 const candidateLegend=candidates.map(({legend})=>{
  const combo=cohortCombos.get(legend.combo.combo_key);
  if(combo)return {...legend,combo,label:combo.label};
  // Duplicate run numbers belong to the cohort that assigned them.
  return {...legend,label:legend.label.replace(/ · Run \d+$/,'')};
 });
 const directory=directoryQuery.data?.runs;
 const summaries=new Map(directory?.map(item=>[item.run_id,item]));
 const selectedSummaries=runs.flatMap(id=>summaries.get(id) ?? []);
 const options=new Map<string,RunChoice>();
 for(const [index, legend] of candidateLegend.entries()){
  const key=legend.combo.combo_key;
  if(!directory || runs.includes(key))options.set(key,{key,label:legend.label,index:legend.index,letter:legend.letter,failure:candidates[index].failure?.code});
 }
 for(const candidate of directory??[]){
  const key=candidate.run_id;
  if(!canCompareRun(candidate)&&!runs.includes(key))continue;
  const saved=options.get(key);
  const reason=selectedSummaries.length!==runs.length?'Selected run details are unavailable'
   :comparisonIssue([...selectedSummaries,candidate]);
  options.set(key,{...saved,key,label:choiceLabel(candidate),reason});
 }
 const pick=options.size>0&&<ComboSelector options={[...options.values()]} selected={runs} onChange={changeRuns}/>;
 const active=tab===home?data:entry;
 const legend=candidateLegend.filter(item=>runs.includes(item.combo.combo_key));
 const props={state:tab==='lines'||tab==='global'?{...activeState,session}:activeState,navigate,legend,api};
 const tabFailure=tabRetry.error?<Failure {...tabRetry} runId={runId}/>:undefined;
 const loadingTab=<p role="status">Loading {tabs.find(item=>item.id===tab)?.label}…</p>;
 const lineView=data&&tab==='lines'&&<LineView {...props} meta={data.meta} codes={reports?.codes??[]}
  data={entry as CompareLines|CompareAllLines|undefined}
  agreement={agreementQuery.data}
  agreementFailure={agreementRetry.error?<Failure {...agreementRetry} runId={runId}/>:undefined}
  fallback={tabFailure??(session?loadingTab:<p>No sessions available</p>)}/>;

 const globalView=data&&tab==='global'&&<GlobalView {...props} meta={data.meta}
  data={entry as CompareGlobals|undefined} fallback={tabFailure??loadingTab}/>;

 return <section className="compare-app">{data&&<ComparisonHeader key={runsKey} api={api} data={data.meta} run={run?.run_id===runId?run:undefined} runId={runId} task={detection?DETECTION_TASK:CODING_TASK}/>}
 {runQuery.error&&<p role="alert">{errorMessage(runQuery.error)}</p>}
 {pick}
 {data?<>
 {tabs.length>1&&<div role="tablist" aria-label="Compare screens">{tabs.map((item,index)=><Button key={item.id} ref={node=>{tabRefs.current[index]=node;}} type="button" role="tab" variant={tab===item.id?'default':'secondary'} id={`compare-tab-${item.id}`} aria-selected={tab===item.id} aria-controls="compare-panel" tabIndex={tab===item.id?0:-1} onClick={()=>navigate({...activeState,tab:item.id})} onKeyDown={event=>{
  let next:number;if(event.key==='ArrowRight')next=(index+1)%tabs.length;else if(event.key==='ArrowLeft')next=(index+tabs.length-1)%tabs.length;else if(event.key==='Home')next=0;else if(event.key==='End')next=tabs.length-1;else return;
  event.preventDefault();tabRefs.current[next]?.focus();navigate({...activeState,tab:tabs[next].id});
 }}>{item.label}</Button>)}</div>}
 <CodeLegend codes={reports?.codes??[]}/>
 <div role={tabs.length>1?'tabpanel':undefined} id="compare-panel" aria-labelledby={tabs.length>1?`compare-tab-${tab}`:undefined} tabIndex={tabs.length>1?0:undefined}>{lineView||globalView||tabFailure||(!active?loadingTab:tab==='deep-dive'?<DeepDive {...props} meta={data.meta} codes={reports?.codes??[]} data={active as Report}/>:<ReportView key={tab} report={active as Report} legend={legend} linked={!detection} showTitle={!detection} state={activeState} navigate={navigate}/>)}</div></>:cohortRetry.error?<Failure {...cohortRetry} runId={runId}/>:<p role="status">Loading Compare…</p>}</section>;
}
