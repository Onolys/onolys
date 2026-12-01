# Your rating

How should I think about the clinician's own rating of a session? What users can enter today.

**Audience:** users and contributors.

## What is offered today

Clinician self-rating is not offered. The web app has no rating card. The only input a user gives is:

- Audio and a "Change goal" on the upload screen. Start saves the session with a final "no rating" card (`no_rating`), so the evaluation runs on Onolys's own reading.
- The speaker pick, once the transcript is ready (the speaker gate, shown until speakers are confirmed).

There is no "Your rating" step in the session timeline and nothing to fill in while processing runs. The processing screen shows a "Keep this tab open until upload finishes" hint during upload, and "We'll wait here for your choice" while waiting on speakers; it shows no leave-or-stay hint from validation through the evaluation run.

## Change goal recovery

An interview session saves its change goal from the scenario's seeded draft when it ends. If that save fails with a goal the API rejects, or the draft has no goal, the session page shows a goal-only form (`PUT /sessions/{id}/rating` with the final no-rating card) until the goal is stored. A failed draft read shows a message and leaves the goal field available for manual entry. The form is hidden once the goal is final or a run has started.

API details: [../reference/public-api.md](../reference/public-api.md). Mission note on rating cards: [../mission.md](../mission.md).
