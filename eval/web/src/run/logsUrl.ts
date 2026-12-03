import { getConfig } from '../config';

/** Cloud Logging deep links use the cell's run ID. Units with no cell yet carry placeholder IDs. */
const LOGS_DURATION = 'P14D';
/** Max run ids in one run-level query, to stay under URL limits. */
const MAX_LOGS_IDS = 40;

const BASE = 'https://console.cloud.google.com/logs/query';
const /** Wrap a filter value in double quotes and escape embedded quotes and backslashes. */ quote = (id: string) => `"${id.replace(/\\/g, '\\\\').replace(/"/g, '\\"')}"`;
/** encodeURIComponent leaves ( ) ' ! * ~ raw; the Cloud Console treats parentheses in the URL as its own state syntax and drops the query, so encode them too. */
const /** Preserve the full worker filter when embedding it in a Logs Explorer link. */ enc = (s: string) => encodeURIComponent(s).replace(/[!'()*~]/g, c => '%' + c.charCodeAt(0).toString(16).toUpperCase());
/** Scope the Logs Explorer query to the configured Cloud Run worker and the last 14 days. */
function url(filter: string): string {
  const { project, workerService } = getConfig().logging;
  const query = `resource.type="cloud_run_revision" AND resource.labels.service_name=${quote(workerService)} AND ${filter}`;
  return `${BASE};query=${enc(query)};duration=${LOGS_DURATION}?project=${project}`;
}

export const /** Omit missing IDs, cell placeholders and human references when building worker log links. */ isWorkerRunId = (id: string | null | undefined): id is string => !!id && !id.startsWith('cell-') && !id.startsWith('human-');

/** Logs link for one unit run id, or null when there is none. */
export function unitLogsUrl(runId: string | null | undefined): string | null {
  return isWorkerRunId(runId) ? url(`jsonPayload.run_id=${quote(runId)}`) : null;
}

export interface RunLogsLink { url: string; truncated: boolean; used: number; total: number }

/** Logs link for a set of unit run ids (OR, first 40; `truncated` says ids were dropped). Null when no usable ids. */
export function runLogsUrl(runIds: readonly (string | null | undefined)[]): RunLogsLink | null {
  const all = [...new Set(runIds.filter(isWorkerRunId))];
  if (!all.length) return null;
  const used = all.slice(0, MAX_LOGS_IDS);
  const filter = used.length === 1 ? `jsonPayload.run_id=${quote(used[0])}` : `jsonPayload.run_id=(${used.map(quote).join(' OR ')})`;
  return { url: url(filter), truncated: all.length > used.length, used: used.length, total: all.length };
}
