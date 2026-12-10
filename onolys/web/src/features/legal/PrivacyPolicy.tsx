import { CONTACT_EMAIL } from "../../config";
import { LegalPage } from "./LegalPage";

/** Explain what Onolys collects during MITI practice and how users can control their data. */
export function PrivacyPolicy() {
  const mail = <a href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a>;
  return (
    <LegalPage title="Privacy Policy" updated="2026-12-04">
      <p>This policy explains what Onolys collects when you practice MITI coding, why, and the control you keep.</p>

      <h2>Your data is yours</h2>
      <ul>
        <li>Your data is stored only for you, under your account.</li>
        <li>
          No other user can access your sessions, transcripts and reports. Our service and the providers listed below process
          them only to run Onolys.
        </li>
        <li>You have full control over your data.</li>
        <li>You can delete your data at any time.</li>
      </ul>

      <h2>What we collect</h2>
      <ul>
        <li>Your account email address and sign-in details.</li>
        <li>Session audio you upload, and the transcripts made from it.</li>
        <li>
          In an AI practice interview, your voice is streamed to a third-party AI provider and the recording becomes a session.
          We also keep the interview scenario, voice, duration and state.
        </li>
        <li>Ratings you submit, and the coding reports we generate for your sessions.</li>
        <li>Basic usage counters (for example, how many sessions you ran in a day) to apply fair-use limits.</li>
      </ul>

      <h2>Why we collect it</h2>
      <p>We use your session data to transcribe your session, code it and show you the report. We do not sell your data.</p>

      <h2>Please upload only role-play or de-identified sessions</h2>
      <p>Onolys is a practice tool. Do not upload recordings that identify real patients.</p>

      <h2>How to delete your data</h2>
      <p>
        Open a session and choose Delete. This permanently removes that session&apos;s audio, transcript, rating and all report
        versions. Usage counters and interview records (scenario, voice and duration of any practice interview) are kept. To
        remove your whole account and everything in it, including those, contact us at {mail} and we will do it for you.
      </p>

      <h2>Service providers</h2>
      <p>These providers help us run Onolys.</p>
      <ul>
        <li>Our cloud hosting provider: sign-in, database, file storage and speech-to-text.</li>
        <li>
          Third-party frontier AI model providers read your transcript to identify the clinician and produce coding and tips. Our contracts with them
          prohibit using your data to train their models.
        </li>
      </ul>

      <h2>Analytics and cookies</h2>
      <p>
        We use Google Analytics to understand how people use Onolys. It records which named pages you visit, which steps you
        take, which steps succeed or fail, and which tracked buttons or links you click. It also receives device and browser information, approximate location,
        campaign and referral tags when present, and a one-way hashed account ID when you are signed in.
      </p>
      <p>
        Analytics does not receive email addresses, names, session titles or IDs, change goals, file names, transcripts or raw
        account IDs. We do not use analytics for advertising or enable Google signals.
      </p>
      <p>
        Analytics is on by default where enabled and uses the <code>_ga</code> and <code>_ga_*</code> cookies. Choose Accept or
        Decline in the cookie notice and change your choice at any time in Settings. Declining stops collection and deletes
        these cookies.
      </p>
      <p>Your browser can use local storage to keep you signed in and to remember your theme and analytics choice.</p>

      <h2>Security</h2>
      <p>
        Data is kept in access-controlled cloud storage and sent over encrypted connections. No system is perfectly secure, so
        tell us right away if you suspect a problem.
      </p>

      <h2>Contact</h2>
      <p>Questions or requests: {mail}.</p>
    </LegalPage>
  );
}
