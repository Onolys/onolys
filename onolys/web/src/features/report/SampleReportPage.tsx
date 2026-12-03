/**
 * Sample-report page: the bundled made-up report and transcript, rendered through the
 * same view as the real page. Public, read-only, and makes no network request.
 */
import {
  drinkingSampleNotCoded,
  drinkingSampleReport,
  drinkingSampleTurns,
} from "./sample";
import { NOTE } from "@ds";
import { ReportView, type TurnsState } from "./ReportView";

const TURNS: TurnsState = { status: "ready", turns: drinkingSampleTurns };

/** Show the example role-play through the same report view used for saved sessions. */
export function SampleReportPage() {
  return (
    <ReportView
      report={drinkingSampleReport}
      turns={TURNS}
      title="Sample report"
      notCoded={drinkingSampleNotCoded}
      headerSlot={<p className={NOTE}>Example report from a made-up role-play conversation.</p>}
    />
  );
}
