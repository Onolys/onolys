import { DataTable, type Column, Disclosure } from '@ds';
import type { CompareLineTable, LineAgreementRow } from './compareApi';
import { EvalLink } from './CompareLink';
import type { ComboLegendEntry } from './compareTypes';
import { ALL_SESSIONS, type CompareUrlState } from './compareUrl';
import { comboLetterOf, pct } from './report/helpers';
import { sessionLabel, type SessionLabels } from './sessionLabel';
import { followRow } from './line/lineShared';

const title = 'Agreement by session';
/** List run agreement percentages by session, with links to inspect the saved lines. */
export function LineTable({ data, state, labels, legend }: {
 data: CompareLineTable;
 state: CompareUrlState;
 labels: SessionLabels;
 legend: ComboLegendEntry[];
}) {
 if (data.missing) return null;
 const label = ({ session_id }: LineAgreementRow) => session_id === ALL_SESSIONS ? 'All' : sessionLabel(labels, session_id);
 const columns: Column<LineAgreementRow>[] = [
  {
   key: 'session', header: 'Session', value: label,
   render: row => <EvalLink state={{ ...state, view: 'compare', tab: 'lines', session: row.session_id, turn: undefined }}
    aria-current={row.session_id === state.session ? 'true' : undefined}>{label(row)}</EvalLink>,
  },
  ...(state.runs ?? []).map((key, index): Column<LineAgreementRow> => ({
   key: `run:${key}`, header: comboLetterOf(legend, key),
   priority: index === 0 ? undefined : 'low',
   value: row => row.runs[key]?.value,
   render: row => row.runs[key]?.value == null ? 'n/a' : pct(row.runs[key].value),
  })),
 ];
 return <Disclosure label={title}>
  {/* Pointer clicks anywhere in a row use the same link as keyboard navigation. */}
  <div className="line-agreement" role="presentation" onClick={followRow}>
   <DataTable rows={data.rows} columns={columns} rowKey={row => row.session_id} ariaLabel={title} searchLabel="Search sessions" />
  </div>
 </Disclosure>;
}
