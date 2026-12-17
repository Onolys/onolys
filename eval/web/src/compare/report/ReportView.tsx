import { useMemo } from 'react';
import { Disclosure } from '@ds';
import { failedCombos } from '../failedCombos';
import type { CompareNavigate } from '../CompareLink';
import type { ComboLegendEntry } from '../compareTypes';
import type { ReportCode } from '../compareApi';
import type { CompareUrlState } from '../compareUrl';
import { ChartCard } from './ChartCard';
import { ReportCtx, type ReportContext } from './context';
import './registerCharts';
import { getChart } from './registry';
import type { Report } from './types';

/** Render each report section with its registered renderer and its configured disclosure. */
export function ReportView({ report, legend, state, navigate, linked = true, showTitle = true, codes = [] }: { codes?: ReportCode[]; report: Report; legend: ComboLegendEntry[]; state: CompareUrlState; navigate: CompareNavigate; linked?: boolean; showTitle?: boolean }) {
  const { meta } = report;
  const ctx = useMemo<ReportContext>(() => ({
    state, navigate, linked, codes,
    failed: new Map(failedCombos(meta).filter(f => f.all).map(f => [f.combo_key, f])),
  }), [state, navigate, meta, linked, codes]);
  return <ReportCtx.Provider value={ctx}><div className="report-view" data-report={report.title}>
    {showTitle && <h2>{report.title}</h2>}
    {report.sections.map(section => {
      const chart = getChart(section.chart.use);
      if (!chart) return <p key={section.id} role="alert">Unknown chart {section.chart.use}</p>;
      const props = { rows: section.rows, options: section.chart.with, combos: legend, cohort: section.cohort, notes: section.notes, labels: meta.session_labels };
      const content = <chart.Component {...props} />;
      const sectionView = <section key={section.id} data-section={section.id} className="report-section">
        {chart.standalone ? content : <ChartCard title={section.title} caption={section.caption} props={props}>{content}</ChartCard>}
      </section>;
      return section.collapsed ? <Disclosure key={section.id} label={`Show ${section.title.toLowerCase()}`}>{sectionView}</Disclosure> : sectionView;
    })}
  </div></ReportCtx.Provider>;
}
