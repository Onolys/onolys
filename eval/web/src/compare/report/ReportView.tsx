import { useEffect, useMemo, type ReactNode } from 'react';
import { failedCombos } from '../failedCombos';
import type { CompareNavigate } from '../CompareLink';
import type { ComboLegendEntry } from '../compareTypes';
import type { CompareUrlState } from '../compareUrl';
import { ChartCard } from './ChartCard';
import { ReportCtx, type ReportContext } from './context';
import './registerCharts';
import { getChart } from './registry';
import type { Report } from './types';
import { Disclosure } from '@ds';

/** Render each report section with its registered renderer and its configured disclosure. */
export function ReportView({ report, legend, state, navigate, footer, linked = true, showTitle = true }: { report: Report; legend: ComboLegendEntry[]; state: CompareUrlState; navigate: CompareNavigate; footer?: ReactNode; linked?: boolean; showTitle?: boolean }) {
  const { meta } = report;
  const ctx = useMemo<ReportContext>(() => ({
    state, navigate, labels: meta.session_labels, hasHuman: meta.has_human, linked,
    comboLabels: new Map(meta.combos.map(combo => [combo.combo_key, combo.label])),
    failed: new Map(failedCombos(meta).filter(f => f.all).map(f => [f.combo_key, f])),
  }), [state, navigate, meta, linked]);
  useEffect(() => { if (state.metric) document.querySelector(`[data-item="${CSS.escape(state.metric)}"]`)?.scrollIntoView?.({ block: 'start' }); }, [state.metric, report]);
  return <ReportCtx.Provider value={ctx}><div className="report-view" data-report={report.title}>
    {showTitle && <h2>{report.title}</h2>}
    {report.sections.map(section => {
      const chart = getChart(section.chart.use);
      if (!chart) return <p key={section.id} role="alert">Unknown chart {section.chart.use}</p>;
      const props = { rows: section.rows, options: section.chart.with, combos: legend, cohort: section.cohort, notes: section.notes, labels: meta.session_labels };
      const content = <chart.Component {...props} />;
      const sectionView = <section key={section.id} data-section={section.id} className="report-section">
        {chart.pivot
          ? <ChartCard title={section.title} caption={section.caption} props={props} pivot={chart.pivot(props)}>{content}</ChartCard>
          : content}
      </section>;
      return section.collapsed ? <Disclosure key={section.id} label={`Show ${section.title.toLowerCase()}`}>{sectionView}</Disclosure> : sectionView;
    })}
    {footer}
  </div></ReportCtx.Provider>;
}
