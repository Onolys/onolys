import { ApiErrorCode } from '../../../../onolys/web/src/api/errorCodes';
import { NOTE } from '@ds';
import { Fragment, useEffect, useRef, useState, type ReactNode } from 'react';
import type { CompareAllLines, CompareLines, CompareLineTable, CompareTurn, ReportCode } from './compareApi';
import { ALL_SESSIONS, modelPairFilter } from './compareUrl';
import { comboIndex, comboLetterOf } from './report/helpers';
import { sessionLabel } from './sessionLabel';
import type { CompareTabProps } from './compareTypes';
import { LineFilters } from './line/LineFilters';
import { HumanQualityLabel, LaneTable } from './line/LaneTable';
import { LinePopup } from './line/LinePopup';
import { changedInputsMessage } from './line/lineShared';
import { LineTable } from './LineTable';
import { HUMAN, LINE_MULTI, LINE_NONE } from '../constants';
import { humanLane, isModelLane } from './compareApi';
import './lineView.css';
const /** Group turns with several codes under the multi-code filter and empty sets under none. */ category=(value:string[])=>value.length>1?LINE_MULTI:value[0]??LINE_NONE;
const /** Compare the human and predicted codes without depending on their order. */ same=(a:string[],b:string[])=>a.length===b.length&&a.every(code=>b.includes(code));
type LineLanesProps = CompareTabProps<CompareLines|CompareAllLines> & { codes: ReportCode[] };

/** Keep the agreement summary available while the transcript lanes load or report an error. */
export function LineView({data,agreement,agreementFailure,fallback,...props}:Omit<LineLanesProps,'data'>&{
 data?:CompareLines|CompareAllLines;
 agreement?:CompareLineTable;
 agreementFailure?:ReactNode;
 fallback?:ReactNode;
}) {
 const single=data&&!('sessions' in data)?data:undefined;
 const session=props.state.session??single?.session_id??(data?ALL_SESSIONS:undefined);
 return <section className="line-view">
  <h2>Session view</h2>
  {agreement&&<LineTable data={agreement} state={{...props.state,session}} labels={props.meta.session_labels} legend={props.legend}/>}
  {agreementFailure}
  {data?<LineLanes {...props} data={data}/>:fallback}
 </section>;
}

/** Apply transcript filters across sessions and fetch the selected turn's saved output for inspection. */
function LineLanes({data,meta,state,navigate,legend,api,codes}:LineLanesProps) {
 const all='sessions' in data,sessions=all?data.sessions:[data],single=all?undefined:data,first=sessions[0];
 const [popup,setPopup]=useState<{key:string;data?:CompareTurn;error?:unknown;pending?:boolean}>();const [attempt,setAttempt]=useState(0);
 const [showReasons,setShowReasons]=useState(true);
 const returnFocus=useRef<HTMLElement|null>(null);const triggers=useRef<Record<string,HTMLButtonElement|null>>({});
 const selected=state.runs??[],keys=JSON.stringify(selected);
 const modelCodes=modelPairFilter(state);
 const popupKey=JSON.stringify([single?.session_id,state.turn,keys,modelCodes]);
 useEffect(()=>{
  if(!single||!state.turn||(!modelCodes&&(!single.has_human||single.missing==='human'||single.missing==='both')))return;
  const controller=new AbortController();
  const codeOption: [true] | []=modelCodes?[true]:[];
  returnFocus.current=triggers.current[state.turn]??returnFocus.current;
  api.compareTurn(JSON.parse(keys) as string[],single.session_id,state.turn,controller.signal,...codeOption).then(value=>{if(!controller.signal.aborted)setPopup({key:popupKey,data:value});}).catch(error=>{if(!controller.signal.aborted)setPopup({key:popupKey,error});});
  return ()=>controller.abort();
 },[api,single,state.turn,keys,popupKey,attempt,modelCodes]);
 const change=(next:Partial<typeof state>)=>navigate({...state,...next,view:'compare',tab:'lines',turn:undefined});
 const letter=(key:string)=>comboLetterOf(legend,key);
 const index=(key:string)=>comboIndex(legend,key);
 /** Per-session rows after the code / prediction / only-disagree filters; the same filters apply to every session. */
 const derive=(d:CompareLines)=>{
  const human=humanLane(d.lanes);
  const lane=(key:string)=>{
   const value=d.lanes[key];
   return isModelLane(value)?value:undefined;
  };
  const laneDisagrees=(key:string,turnId:string)=>{
   const item=lane(key);
   return human[turnId]!==undefined&&item&&!item.missing&&item.turns[turnId]?.some(row=>!same(row,human[turnId]));
  };
  const isDisagreement=(turnId:string)=>state.combo?Boolean(laneDisagrees(state.combo,turnId)):Boolean(d.disagreement[turnId]);
  const axisMatches=(key:string,code:string|undefined,turnId:string)=>{
   const item=lane(key);
   const rows=key===HUMAN?[human[turnId]]:item?.missing?undefined:item?.turns[turnId];
   return rows?.some(row=>!code||category(row)===code);
  };
  const turns=d.turns.filter(turn=>{
   if(state.rowLane&&state.columnLane){
    if(!turn.is_clinician||(!modelCodes&&human[turn.id]===undefined))return false;
    if(state.rowLane===state.columnLane&&state.code&&state.metric&&state.code!==state.metric)return false;
    return axisMatches(state.rowLane,state.code,turn.id)&&axisMatches(state.columnLane,state.metric,turn.id);
   }
   if(state.only==='disagree'&&!isDisagreement(turn.id))return false;
   if(state.code===LINE_MULTI&&state.metric===LINE_MULTI)return human[turn.id]!==undefined&&([human[turn.id],...(state.combo?lane(state.combo)?.turns[turn.id]??[]:[])].some(row=>category(row)===LINE_MULTI));
   if(state.code&&(human[turn.id]===undefined||category(human[turn.id])!==state.code))return false;
   if(state.metric){const lanes=state.combo?[state.combo]:selected;if(!lanes.some(key=>lane(key)?.turns[turn.id]?.some(row=>category(row)===state.metric)))return false;}
   return true;
  });
  const unusable=!modelCodes&&(!d.has_human||d.missing==='human'||d.missing==='both'||d.gold.utterance_codes===null);
  return {human,lane,turns,unusable,differing:unusable?0:d.turns.filter(turn=>isDisagreement(turn.id)).length};
 };
 const derived=sessions.map(derive);
 const canToggleReasons=derived.some(item=>selected.some(key=>item.lane(key)?.supports_reasons));
 const sessionOnly=Boolean(single&&derived[0].unusable);
 if(sessionOnly&&single?.gold.quality_label===null)return <UnavailableHuman data={single}/>;
 const active=popup?.key===popupKey?popup:undefined;
 const differingCount=derived.reduce((sum,item)=>sum+item.differing,0);
 const labels=meta.session_labels;
 const inspect=(sessionId:string)=>(id:string,trigger:HTMLElement)=>{returnFocus.current=trigger;navigate({...state,view:'compare',tab:'lines',session:sessionId,turn:id});};
 const filtering=Boolean(state.code||state.metric||state.only||state.rowLane||state.columnLane);
 const section=(d:CompareLines,item:ReturnType<typeof derive>)=><Fragment key={d.session_id}>
  {all&&<h3>{sessionLabel(labels,d.session_id)}</h3>}
  {item.unusable?<UnavailableHuman data={d}/>:<>
   <LaneTable turns={item.turns} selected={selected} human={item.human} qualityLabel={d.gold.quality_label} lane={item.lane} showReasons={!canToggleReasons||showReasons} letter={letter} index={index} inspect={inspect(d.session_id)} setTrigger={(id,node)=>{triggers.current[id]=node;}}/>
   {d.dataset_notes.map((note,i)=><p key={i} className={`line-verbatim ${NOTE}`}>{note}</p>)}
   </>}
 </Fragment>;
 return <><LineFilters sessionOnly={sessionOnly} state={state} sessionId={all?ALL_SESSIONS:first.session_id} sessions={meta.header.line_sessions??sessions.map(d=>({session_id:d.session_id,matched_lines:null}))} labels={labels} codes={codes} differing={differingCount} laneLabel={key=>key===HUMAN?'Human':letter(key)} reasons={canToggleReasons?{shown:showReasons,setShown:setShowReasons}:undefined} change={change}/>
 {sessions.map((d,i)=>all&&filtering&&derived[i].turns.length===0&&!derived[i].unusable?null:section(d,derived[i]))}
 {all&&data.unavailable.map(({session_id,reason})=><Fragment key={session_id}>
  <h3 className="line-verbatim">{sessionLabel(labels,session_id)}</h3>
  <p className={NOTE}>{reason===ApiErrorCode.CONFLICT?changedInputsMessage:'Saved lines are unavailable for this session.'}</p>
 </Fragment>)}
 {all&&filtering&&derived.length>0&&derived.every(item=>item.turns.length===0&&!item.unusable)&&<p>No matching lines</p>}
 <LinePopup turnId={single?state.turn:undefined} selected={selected} letter={letter} index={index} loaded={active}
  lane={key=>derived[0]?.lane(key)}
  retry={()=>{if(active&&!active.pending){setPopup({...active,pending:true});setAttempt(n=>n+1);}}} onClose={()=>navigate({...state,turn:undefined})} returnFocus={returnFocus}/>
 </>;
}

/** Keep the dataset quality label visible when the human reference or line-level labels are missing. */
function UnavailableHuman({ data }: { data: CompareLines }) {
 return <>
  <div className="text-sm"><strong>Human</strong><HumanQualityLabel value={data.gold.quality_label} /></div>
  <p className={NOTE}>{data.has_human ? 'no line-level output (human)' : 'no human reference'}</p>
 </>;
}
