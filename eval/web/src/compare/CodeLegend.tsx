import type { ReportCode } from './compareApi';
import { Disclosure } from '@ds';

/** Display form of a code everywhere it is listed: uppercase id plus the engine's label. */
export const /** Keep code IDs visible beside their names in the human and prediction filters. */ codeText = (code: ReportCode) => `${code.id.toUpperCase()} · ${code.label}`;

/** One collapsible legend of the evaluation's codes, fed by `codes` from `/reports`. */
export function CodeLegend({ codes }: { codes: ReportCode[] }) {
 if (!codes.length) return null;
 return <Disclosure label="Code legend"><dl className="code-legend">{codes.map(code => <div key={code.id}><dt>{code.id.toUpperCase()}</dt><dd>{code.label}</dd></div>)}</dl></Disclosure>;
}
