import { Link } from "react-router";
import { Button, LINK, NOTE } from "@ds";
import { gaMeasurementId } from "../../config";
import { ROUTES } from "../../constants";
import { setConsent, useConsent } from "./consent";

/** Ask for an analytics preference without taking focus away from the page. */
export function ConsentBanner() {
  const consent = useConsent();
  if (!gaMeasurementId() || consent !== "unanswered") return null;

  return (
    <div
      id="analytics-consent-banner"
      role="region"
      aria-label="Analytics cookies"
      className="fixed inset-x-0 bottom-0 z-30 max-h-(--consent-banner-height) overflow-y-auto border-t border-border bg-background px-4 pt-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] shadow-lg"
    >
      <div className="mx-auto flex max-w-5xl flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <p className={NOTE}>
          We use Google Analytics cookies to understand how people use Onolys. You can change your choice in Settings.{" "}
          <Link className={LINK} to={ROUTES.privacy}>Privacy policy</Link>
        </p>
        <div className="flex shrink-0 flex-wrap gap-2">
          <Button type="button" variant="outline" onClick={() => setConsent("declined", "banner")}>
            Decline
          </Button>
          <Button type="button" onClick={() => setConsent("accepted", "banner")}>
            Accept
          </Button>
        </div>
      </div>
    </div>
  );
}
