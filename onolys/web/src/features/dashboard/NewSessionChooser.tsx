/** New-session page: the two landing cards, AI interview and code a recording, with usage and cap behaviour. */
import {
  Button,
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  Section,
  H1,
  PAGE,
  Notice,
} from "@ds";
import { Link } from "react-router";
import { useAuth } from "@ds/auth";
import { ApiErrorCode, messageFor } from "../../api/errorCodes";
import { interviewCapText } from "../interview/capText";
import { UsageCount } from "../usage/UsageCount";
import { blockingPeriod, formatBlockingReset } from "../usage/usage";
import { useUsage } from "../usage/useUsage";
import { ROUTES } from "../../constants";
import { CONTACT_EMAIL } from "../../config";
import { useFlags } from "../flags/useFlags";

const TITLE = "m-0 text-lg font-semibold leading-tight";

/** Firebase displayName (trimmed), else the email's local part, else nothing. */
export function greetingName(
  user: { displayName?: string | null; email?: string | null } | null,
): string {
  const name = user?.displayName?.trim();
  if (name) return name;
  return user?.email?.split("@")[0]?.trim() ?? "";
}

/** Show quota notices and disable new recordings or interviews when their allowance runs out. */
export function NewSessionChooser() {
  const { user } = useAuth();
  const name = greetingName(user);
  const { flags, isPending } = useFlags();
  const usage = useUsage();
  const currentUsage = usage.isError ? undefined : usage.data;
  const blocking = blockingPeriod(currentUsage, "eval");
  const interviewBlocking = blockingPeriod(currentUsage, "interview");
  return (
    <div className={PAGE}>
      <h1 className={H1}>{name ? `Welcome ${name}` : "Welcome"}</h1>
      <div className="grid grid-cols-[repeat(auto-fit,minmax(16rem,1fr))] gap-4">
        {flags.ai_interview ? (
          <Section aria-labelledby="card-interview" className="flex">
            <Card className="w-full">
              <CardHeader>
                <h2 id="card-interview" className={TITLE}>
                  Practise with an AI client
                </h2>
                <CardDescription>
                  A 10-minute role-play, then rated like any recording.
                </CardDescription>
              </CardHeader>
              <CardContent className="grid gap-3">
                {interviewBlocking ? (
                  <Notice>{interviewCapText(interviewBlocking)}</Notice>
                ) : null}
              </CardContent>
              <CardFooter className="justify-between">
                {interviewBlocking ? (
                  <Button type="button" disabled>
                    Start AI Interview
                  </Button>
                ) : (
                  <Button asChild>
                    <Link to={ROUTES.interviewNew} data-track="start_interview">
                      Start AI Interview
                    </Link>
                  </Button>
                )}
                <UsageCount kind="interview" />
              </CardFooter>
            </Card>
          </Section>
        ) : null}
        {flags.coding_miti ? (
          <Section aria-labelledby="card-upload" className="flex">
            <Card className="w-full">
              <CardHeader>
                <h2 id="card-upload" className={TITLE}>
                  Code a recording
                </h2>
                <CardDescription>Bring a session you recorded.</CardDescription>
              </CardHeader>
              <CardContent className="grid gap-3">
                {blocking ? (
                  <Notice>
                    {messageFor(ApiErrorCode.MONTHLY_CAP_REACHED, {
                      resetsAt: formatBlockingReset(blocking),
                    })}
                  </Notice>
                ) : null}
              </CardContent>
              <CardFooter className="justify-between">
                {blocking ? (
                  <Button type="button" disabled>
                    New session
                  </Button>
                ) : (
                  <Button asChild>
                    <Link to={ROUTES.sessionNew} data-track="new_session">
                      New session
                    </Link>
                  </Button>
                )}
                <UsageCount kind="eval" />
              </CardFooter>
            </Card>
          </Section>
        ) : null}
        {!isPending && !flags.ai_interview && !flags.coding_miti ? (
          <p>
            No session types available.{" "}
            <a href={`mailto:${CONTACT_EMAIL}`}>Contact us.</a>
          </p>
        ) : null}
      </div>
    </div>
  );
}
