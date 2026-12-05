import { Button, H1, LINK, NOTE } from "@ds";
import { setConsent, useConsent } from "../../app/analytics/consent";
import { describeError } from "../../api/errors";
import { CONTACT_EMAIL, gaMeasurementId } from "../../config";
import { UsageLeft } from "../usage/UsageLeft";
import { useUsage } from "../usage/useUsage";
import { formatResetDate } from "../usage/usage";
import { ErrorCard } from "../../api/ErrorCard";

const H2 = "m-0 text-xl font-semibold";
const SECTION = "grid gap-3";

/** Display usage quotas, the analytics preference, and account-removal information. */
export function Settings() {
  const usage = useUsage();
  const analyticsOn = useConsent() !== "declined";
  const usageErr = usage.error ? describeError(usage.error) : null;
  const removal = <a className={LINK} href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a>;

  return (
    <div className="grid gap-6">
      <h1 className={H1}>Settings</h1>

      <section aria-labelledby="usage-h" className={SECTION}>
        <h2 id="usage-h" className={H2}>
          Usage
        </h2>
        {usage.data ? (
          <>
            <p>
              Coding runs: <UsageLeft kind="eval" />
              {formatResetDate(usage.data.eval.month.resets_at)
                ? `. Monthly limit resets on ${formatResetDate(usage.data.eval.month.resets_at)}`
                : ""}
            </p>
            <p>
              Interviews: <UsageLeft kind="interview" />
            </p>
          </>
        ) : usage.isError ? (
          <ErrorCard code={usageErr?.code} reference={usageErr?.requestId} message="We couldn't load your usage.">
            <Button type="button" variant="secondary" onClick={() => void usage.refetch()}>
              Retry
            </Button>
          </ErrorCard>
        ) : (
          <p className={NOTE}>Loading…</p>
        )}
      </section>

      {gaMeasurementId() && (
        <section aria-labelledby="privacy-h" className={SECTION}>
          <h2 id="privacy-h" className={H2}>Privacy</h2>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <Button
              type="button"
              role="switch"
              aria-checked={analyticsOn}
              variant="ghost"
              className="group"
              onClick={() => setConsent(analyticsOn ? "declined" : "accepted", "settings")}
            >
              <span aria-hidden="true" className="flex h-6 w-11 shrink-0 items-center rounded-full border border-muted-foreground bg-muted p-0.5 group-aria-checked:border-primary group-aria-checked:bg-primary">
                <span className="size-4 rounded-full bg-muted-foreground group-aria-checked:translate-x-5 group-aria-checked:bg-primary-foreground" />
              </span>
              Google Analytics
            </Button>
            <p className={NOTE} role="status">Analytics is {analyticsOn ? "on" : "off"}.</p>
          </div>
        </section>
      )}

      <section aria-labelledby="account-h" className={SECTION}>
        <h2 id="account-h" className={H2}>
          Account
        </h2>
        <p>
          Deleting a session removes its audio, transcript, rating and reports. For account removal, contact {removal}.
        </p>
      </section>
    </div>
  );
}
