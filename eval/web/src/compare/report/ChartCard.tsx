import { useId, type ReactNode } from 'react';
import { NOTE } from '@ds';
import type { ChartProps } from './types';
import './charts.css';

/** Present a report section with its heading, caption and supporting dataset notes. */
export function ChartCard({ title, caption, props, children }: { title: string; caption: string; props: ChartProps; children: ReactNode }) {
  const id = useId();
  return <section className="ui-chart-frame" aria-labelledby={`${id}-title`}>
    <h3 id={`${id}-title`} className="ui-chart-title">{title}</h3>
    {caption && <p id={`${id}-caption`} className="ui-chart-caption">{caption}</p>}
    <div className="ui-chart-body" aria-describedby={caption ? `${id}-caption` : undefined}>
      {props.cohort && <p className="chart-cohort">Paired {props.cohort.paired} of {props.cohort.of} sessions</p>}
      {children}
      {props.notes.map((note, i) => <p key={i} className={`${NOTE} mt-2`}>{note}</p>)}
    </div>
  </section>;
}
