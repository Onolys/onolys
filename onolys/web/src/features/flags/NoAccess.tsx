import { H1, PAGE } from "@ds";
import { CONTACT_EMAIL } from "../../config";

/** Shown in place of the app when the account has no access yet. No redirect: the user is signed in and verified. */
export function NoAccess() {
  return (
    <div className={PAGE}>
      <h1 className={H1}>No access yet</h1>
      <p>
        You don't have access yet.{" "}
        <a href={`mailto:${CONTACT_EMAIL}`}>Contact us.</a>
      </p>
    </div>
  );
}
