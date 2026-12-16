import type { Client } from 'openapi-fetch';
import type { components, paths } from '../generated/schema';
import { responseData } from '../responseData';

type Schema = components['schemas'];
export type CompareCoverage = Schema['CompareCoverage'];
export type ComparePairing = Schema['ComparePairing'];
export type CompareCombo = Schema['CompareCombo'];
export type Snippet = Schema['Snippet'];
export type CompareReasoning = Schema['CompareReasoning'];
export type TranscriptTurn = Schema['TranscriptTurn'];
export type LaneReason = Schema['LaneReason'];
export type ModelLane = Schema['ModelLane'];
export type CompareLines = Schema['CompareLines'];
/** The reserved human lane contains codes directly by turn id. */
export function humanLane(lanes: CompareLines['lanes']): Record<string, string[]> {
  const human = lanes.human;
  return human && !isModelLane(human) ? human : {};
}

/** Recognize a model's line output by its boolean rationale capability flag. */
export function isModelLane(lane: CompareLines['lanes'][string] | undefined): lane is ModelLane {
  return lane !== undefined && typeof lane.supports_reasons === 'boolean';
}

export type CompareAllLines = Schema['CompareAllLines'];
export type GlobalReason = Schema['GlobalReason'];
export type GlobalRepeat = Schema['GlobalRepeat'];
export type GlobalSession = Schema['GlobalSession'];
export type CompareGlobals = Schema['CompareGlobals'];
export type LineMatch = Schema['LineMatch'];
export type LineAgreementCell = Schema['LineAgreementCell'];
export type LineAgreementRow = Schema['LineAgreementRow'];
export type CompareLineTable = Schema['CompareLineTable'];
export type CompareTurn = Schema['CompareTurn'];
export type ReportSummary = Schema['ReportSummary'];
export type ReportCode = Schema['ReportCode'];
export type Reports = Schema['Reports'];
export type GlobalTip = Schema['GlobalRepeat']['tips'][number];
type ReasoningQuery = NonNullable<paths['/v1/compare/reasoning']['get']['parameters']['query']>;
export type CompareOptions = Readonly<Omit<ReasoningQuery, 'runs' | 'kind'> & { kind?: 'global' }>;
export type CompareApi = ReturnType<typeof createCompareApi>;

/** Signals malformed API data and gives the comparison view a retry message. */
export class ComparePayloadError extends Error {constructor(){super('The server returned an invalid compare response. Please retry.');this.name='ComparePayloadError';}}
const /** Check for a non-null map of response fields and exclude arrays. */ object = (v:unknown): v is Record<string,unknown> => v !== null && typeof v === 'object' && !Array.isArray(v);
/** Validate the collections and scalar types used by renderers, without deriving metrics. */
type Check = (value:unknown)=>boolean;
const /** Accept text as stored in response fields, including empty strings. */ string:Check=value=>typeof value==='string';
const /** Limit numeric response fields to finite values. */ number:Check=value=>typeof value==='number'&&Number.isFinite(value);
const /** Require true or false in flags consumed by the comparison views. */ boolean:Check=value=>typeof value==='boolean';
const /** Allow an explicit null before applying the field's usual validation. */ nullable=(check:Check):Check=>value=>value===null||check(value);
const /** Require a list whose entries all satisfy the supplied check. */ array=(check:Check):Check=>value=>Array.isArray(value)&&value.every(check);
const /** Verify every value in a keyed response object against the same check. */ record=(check:Check):Check=>value=>object(value)&&Object.values(value).every(check);
const /** Validate required fields and any supplied optional fields while allowing extra keys. */ shape=(required:Record<string,Check>,optional:Record<string,Check>={}):Check=>value=>object(value)&&Object.entries(required).every(([key,check])=>check(value[key]))&&Object.entries(optional).every(([key,check])=>value[key]===undefined||check(value[key]));
const strings=array(string), numericRecord=record(number);
const na=nullable(shape({reason:string}));
const coverage=shape({eval_status:string,cancelled_at:nullable(string),runs_done:number,runs_total:number});
const combo=shape({combo_key:string,label:string,engine:string,engine_version:number,status:string,failed_units:number,model:nullable(string),tier:nullable(string),effort:nullable(string)});
const excluded=array(shape({session_id:string,combo_key:nullable(string),reason:string},{repeat:number,metric:string,failed_code:string}));
const pairing=shape({paired:number,of:number});
const cohorts=record(pairing);
const lineMatch=shape({session_id:string,matched_lines:nullable(number)});
const lineAgreementCell=shape({value:nullable(number),aligned:number},{na:shape({reason:string})});
const lineAgreementTable=shape({
 rows:array(shape({session_id:string,human:shape({aligned:number}),runs:record(lineAgreementCell)})),
},{missing:string});
const globalReason=shape({evidence:array(shape({turn_id:string,quote:string}))},{reason:string,withheld:boolean});
const globalTip=shape({
 rank:number,item_id:string,observation:string,quote:shape({turn_id:string,start:number,end:number,text:string}),
 alternative:string,why_it_matters:string,
},{title:string});
const globalRepeat=shape({
 repeat:number,globals:numericRecord,reasons:record(globalReason),tips:array(globalTip),
},{na:shape({reason:string})});
const transcriptTurn=shape({id:string,speaker:string,is_clinician:boolean,text:string},{start_ms:nullable(number),end_ms:nullable(number)});
const globalResults=shape({sessions:array(shape({session_id:string,human:numericRecord,runs:record(array(globalRepeat))}))});
const note=shape({turn_id:string,codes:strings,note:nullable(string)});
const snippet=shape({session_id:string,combo_key:string,repeat:number,rationale:string,withheld:boolean},{turn_id:string,quote:nullable(string),quote_verified:boolean,evidence:array(shape({turn_id:string,quote:string}))});
const popupLane=shape({missing:nullable(string),codes:array(strings),rationales:array(snippet),agree:nullable(shape({k:number,r:number}))});
const laneReason=shape({code:string,quote:nullable(string)},{rationale:string,withheld:boolean});
const modelLane=shape({missing:nullable(string),n:number,repeats:number,repeat_indices:array(number),turns:record(array(strings)),supports_reasons:boolean,reasons:record(array(array(laneReason)))});
const /** Check the human lane for direct turn-to-code lists and other lanes for model output. */ lineLanes:Check=value=>object(value)&&Object.entries(value).every(([key,lane])=>key==='human'?record(strings)(lane):modelLane(lane));
const common=shape({run_ids:strings,pairing,has_human:boolean,coverage,excluded,session_labels:record(string)});
const progress=shape({done_units:number,total_units:number});

const projections:Record<'reasoning'|'lines'|'turn',Check>={
 reasoning:shape({groups:array(shape({code:string,snippets:array(snippet)},{human_notes:array(shape({session_id:string,turn_id:string,note:string}))})),next_cursor:nullable(string)}),
 lines:shape({
  session_id:string,missing:nullable(string),dataset_notes:strings,
  turns:array(transcriptTurn),
  gold:shape({counts:numericRecord,globals:numericRecord,quality_label:nullable(string),utterance_codes:nullable(array(note))}),
  lanes:lineLanes,disagreement:record(boolean),globals:shape({human:numericRecord,combos:record(array(numericRecord))}),
 }),
 turn:shape({session_id:string,turn_id:string,text:string,human:nullable(shape({codes:strings,note:nullable(string)})),missing:nullable(string),combos:record(popupLane)},{context:array(transcriptTurn)}),
};
const reportRow=shape({metric:string,combo:string,item:nullable(string),session:nullable(string),value:nullable(number),n:number,of:number,repeats:number,na,best:boolean,extra:object});
const reportMeta=shape({
 header:shape({name:nullable(string),dataset_id:nullable(string),sessions:number,repeats:number,progress,pairing,label_coverage:nullable(shape({counts:strings,globals:strings,line_labels:boolean})),coverage},{line_sessions:array(lineMatch)}),
 cohorts,
});
const reportShape=shape({title:string,sections:array(shape({id:string,title:string,caption:string,chart:shape({use:string,with:object}),collapsed:boolean,rows:array(reportRow),cohort:nullable(pairing),notes:strings})),meta:value=>common(value)&&reportMeta(value)&&object(value)&&array(combo)(value.combos)});
/** Reject malformed API data before a comparison renderer can consume it. */
function checked<T>(value: T, check: Check): T {
  if (!check(value)) throw new ComparePayloadError();
  return value;
}

const /** Combine shared metadata checks with the selected endpoint's payload checks, including combo lists where applicable. */ projection = (kind: keyof typeof projections): Check => value =>
  common(value) && projections[kind](value) && object(value) &&
  (kind === 'turn' || array(combo)(value.combos));
const reports = shape({
  evaluation: string,
  tabs: array(shape({ id: string, title: string })),
  codes: array(shape({ id: string, label: string, definition: string })),
});

/** Bind comparison routes to the HTTP client and validate their responses before exposing them to views. */
export function createCompareApi(client: Client<paths>) {
  const runQuery = (runs: string[]) => ({ runs: runs.join(',') });
  return {
    compareReports: async (runs: string[], signal?: AbortSignal) =>
      checked(await responseData(client.GET('/v1/compare/reports', {
        params: { query: runQuery(runs) }, signal,
      })), reports),
    compareReport: async (runs: string[], tab_id: string, signal?: AbortSignal) =>
      checked(await responseData(client.GET('/v1/compare/reports/{tab_id}', {
        params: { path: { tab_id }, query: runQuery(runs) }, signal,
      })), reportShape),
    compareGlobals: async (runs: string[], session: string, globals: string, signal?: AbortSignal) =>
      checked(await responseData(client.GET('/v1/compare/globals', {
        params: { query: { ...runQuery(runs), session, globals } }, signal,
      })), globalResults),
    compareLineTable: async (runs: string[], signal?: AbortSignal) =>
      checked(await responseData(client.GET('/v1/compare/line-table', {
        params: { query: runQuery(runs) }, signal,
      })), lineAgreementTable),
    compareAllLines: async (runs: string[], signal?: AbortSignal, modelCodes = false): Promise<CompareAllLines> => {
      const data = checked(await responseData(client.GET('/v1/compare/lines', {
        params: { query: { ...runQuery(runs), session: 'all', ...(modelCodes ? { model_codes: true } : {}) } }, signal,
      })), shape({ sessions: array(projection('lines')), unavailable: array(shape({ session_id: string, reason: string })) }));
      if (!('sessions' in data)) throw new ComparePayloadError();
      return data;
    },
    compareReasoning: async (runs: string[], options?: CompareOptions, signal?: AbortSignal) =>
      checked(await responseData(client.GET('/v1/compare/reasoning', {
        params: { query: { ...runQuery(runs), ...options } }, signal,
      })), projection('reasoning')),
    compareLines: async (runs: string[], session: string, signal?: AbortSignal, modelCodes = false): Promise<CompareLines> => {
      const data = checked(await responseData(client.GET('/v1/compare/lines', {
        params: { query: { ...runQuery(runs), session, ...(modelCodes ? { model_codes: true } : {}) } }, signal,
      })), projection('lines'));
      if (!('session_id' in data)) throw new ComparePayloadError();
      return data;
    },
    compareTurn: async (runs: string[], session: string, turn_id: string, signal?: AbortSignal, modelCodes = false) =>
      checked(await responseData(client.GET('/v1/compare/turn', {
        params: { query: { ...runQuery(runs), session, turn_id, include_context: true, ...(modelCodes ? { model_codes: true } : {}) } }, signal,
      })), projection('turn')),
  };
}
