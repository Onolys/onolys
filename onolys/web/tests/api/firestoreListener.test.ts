// Runs against the Firestore and Auth emulators (`npm test` starts them): real rules, real listener.
import { deleteApp, getApps, initializeApp, type FirebaseApp } from "firebase/app";
import { connectAuthEmulator, createUserWithEmailAndPassword, getAuth } from "firebase/auth";
import {
  Timestamp,
  connectFirestoreEmulator,
  deleteDoc,
  doc,
  initializeFirestore,
  memoryLocalCache,
  setDoc,
  type Firestore,
} from "firebase/firestore";
import { afterAll, beforeAll, describe, expect, it, vi } from "vitest";
import { EMULATOR_URL } from "@ds/auth/testing";
import { failureView } from "@/api/errors";
import { createFirestoreStatusListener } from "@/api/firestoreListener";
import type { SessionStatusDoc } from "@/api/statusListener";
import { detailToDoc } from "@/features/session/useSessionStatus";
import { SESSION_STATUS_COLLECTION } from "@/constants";
import { server } from "tests/helpers/server";

const PROJECT = "demo-onolys";
const EMULATOR = process.env.FIRESTORE_EMULATOR_HOST!;

let uid = "";
let admin: Firestore;
let adminApp: FirebaseApp;
const listener = () => createFirestoreStatusListener({ emulator: EMULATOR });
let n = 0;
const nextId = () => `fs-${Date.now()}-${n++}`;

/** Write a status doc the way the server does (Admin-style access that bypasses rules). */
const put = (sid: string, data: Record<string, unknown>) => setDoc(doc(admin, SESSION_STATUS_COLLECTION, sid), data);

/** Subscribe and wait for the next callback. */
const first = (sid: string) =>
  new Promise<{ doc?: SessionStatusDoc | null; error?: Error; off: () => void }>((resolve) => {
    const off = listener().subscribe(
      sid,
      (d) => resolve({ doc: d, off: () => off() }),
      (error) => resolve({ error, off: () => off() }),
    );
  });

beforeAll(async () => {
  server.close(); // the mock network layer cannot carry Firestore's gRPC connection; this file needs none of it
  const app = initializeApp({ projectId: PROJECT, apiKey: "test-key" });
  const auth = getAuth(app);
  connectAuthEmulator(auth, EMULATOR_URL, { disableWarnings: true });
  const cred = await createUserWithEmailAndPassword(auth, `fs-${Date.now()}@example.test`, "Passw0rd!x");
  uid = cred.user.uid;
  adminApp = initializeApp({ projectId: PROJECT }, "admin");
  admin = initializeFirestore(adminApp, { localCache: memoryLocalCache() });
  const [host, port] = EMULATOR.split(":");
  connectFirestoreEmulator(admin, host, Number(port), { mockUserToken: "owner" });
});

afterAll(async () => {
  await Promise.all(getApps().map((a) => deleteApp(a)));
  server.listen(); // the shared teardown closes it again
});

describe("firestore status listener (emulator)", () => {
  const ts = (iso: string) => Timestamp.fromDate(new Date(iso));
  const base = {
    uid: "u1",
    step: null,
    progress: 0,
    error_code: null,
    latest_report_version: null,
    transcript_ready: false,
    speaker_confirmed: false,
    rating_submitted: false,
    updated_at: "2026-01-02T03:04:05.000Z",
  };
  const cases: { name: string; raw: Record<string, unknown>; expected: Record<string, unknown> }[] = [
    {
      name: "failed transient with retries left",
      raw: {
        ...base,
        state: "failed",
        progress: 45,
        error_code: "stt_timeout",
        error_kind: "transient",
        retries_left: 2,
        counted: false,
        started_at: ts("2026-01-02T03:00:00.000Z"),
        stage_started_at: ts("2026-01-02T03:04:00.000Z"),
        updated_at: ts("2026-01-02T03:04:05.000Z"),
        waited_ms: 0,
        audio_s: 61.5,
      },
      expected: {
        ...base,
        state: "failed",
        progress: 45,
        error_code: "stt_timeout",
        error_kind: "transient",
        retries_left: 2,
        counted: false,
        started_at: "2026-01-02T03:00:00.000Z",
        stage_started_at: "2026-01-02T03:04:00.000Z",
        waited_ms: 0,
        audio_s: 61.5,
        progress_next: null,
        stage_expected_s: null,
      },
    },
    {
      name: "failed user_file counted, retries 0",
      raw: { ...base, state: "failed", error_code: "audio_too_short", error_kind: "user_file", retries_left: 0, counted: true },
      expected: {
        ...base,
        state: "failed",
        error_code: "audio_too_short",
        error_kind: "user_file",
        retries_left: 0,
        counted: true,
        started_at: null,
        stage_started_at: null,
        waited_ms: 0,
        audio_s: null,
        progress_next: null,
        stage_expected_s: null,
      },
    },
    {
      name: "failed permanent_internal",
      raw: { ...base, state: "failed", error_code: "internal", error_kind: "permanent_internal", retries_left: 0, counted: null },
      expected: {
        ...base,
        state: "failed",
        error_code: "internal",
        error_kind: "permanent_internal",
        retries_left: 0,
        counted: null,
        started_at: null,
        stage_started_at: null,
        waited_ms: 0,
        audio_s: null,
        progress_next: null,
        stage_expected_s: null,
      },
    },
    {
      name: "uploading with progress_next",
      raw: { ...base, state: "uploading", progress: 5, progress_next: 10, stage_expected_s: 30, started_at: ts("2026-01-02T03:04:00.000Z") },
      expected: {
        ...base,
        state: "uploading",
        progress: 5,
        error_kind: null,
        retries_left: null,
        counted: null,
        started_at: "2026-01-02T03:04:00.000Z",
        stage_started_at: null,
        waited_ms: 0,
        audio_s: null,
        progress_next: 10,
        stage_expected_s: 30,
      },
    },
    {
      name: "running with stage timing, waited and flags",
      raw: {
        ...base,
        state: "running",
        step: "tips",
        progress: 70,
        progress_next: 99,
        stage_expected_s: 40,
        waited_ms: 12000,
        audio_s: 300,
        latest_report_version: 1,
        started_at: ts("2026-01-02T03:00:00.000Z"),
        stage_started_at: ts("2026-01-02T03:04:00.000Z"),
        transcript_ready: true,
        speaker_confirmed: true,
        rating_submitted: true,
      },
      expected: {
        ...base,
        state: "running",
        step: "tips",
        progress: 70,
        error_kind: null,
        retries_left: null,
        counted: null,
        latest_report_version: 1,
        started_at: "2026-01-02T03:00:00.000Z",
        stage_started_at: "2026-01-02T03:04:00.000Z",
        waited_ms: 12000,
        audio_s: 300,
        progress_next: 99,
        stage_expected_s: 40,
        transcript_ready: true,
        speaker_confirmed: true,
        rating_submitted: true,
      },
    },
  ];


  const withUid = <T extends Record<string, unknown>>(o: T): T => ({ ...o, uid }) as T;

  it.each(cases)("maps a $name snapshot to a complete status doc (Timestamp -> ISO)", async ({ raw, expected }) => {
    const sid = nextId();
    await put(sid, withUid(raw));
    const got = await first(sid);
    got.off();
    expect(got.error).toBeUndefined();
    expect(got.doc).toEqual(withUid(expected));
  });

  it("delivers later writes, and reports the end of the stream when the doc is deleted", async () => {
    const sid = nextId();
    await put(sid, withUid({ ...base, state: "created" }));
    const seen: (SessionStatusDoc | null)[] = [];
    const waitFor = (pred: () => boolean) => vi.waitFor(() => expect(pred()).toBe(true), { timeout: 4_000 });
    let ended = false; // the rules read resource.data, so a deleted doc ends the listen with an error (or null)
    const off = listener().subscribe(sid, (d) => { seen.push(d); ended = d === null; }, () => { ended = true; });
    await waitFor(() => seen.at(-1)?.state === "created");
    await put(sid, withUid({ ...base, state: "uploading", progress: 5 }));
    await waitFor(() => seen.at(-1)?.state === "uploading");
    await deleteDoc(doc(admin, SESSION_STATUS_COLLECTION, sid));
    await waitFor(() => ended);
    off();
  });

  it.each(cases)("live and REST mappers agree for $name (same doc, same failureView)", async ({ raw }) => {
    const sid = nextId();
    await put(sid, withUid(raw));
    const got = await first(sid);
    got.off();
    const live = got.doc as SessionStatusDoc;
    const iso = (v: unknown) => (v && typeof v === "object" ? (v as { toDate(): Date }).toDate().toISOString() : v);
    const rest = detailToDoc({
      status: raw.state,
      step: raw.step,
      progress: raw.progress,
      error: raw.error_code ? { code: raw.error_code } : null,
      error_kind: raw.error_kind,
      retries_left: raw.retries_left,
      counted: raw.counted,
      latest_report_version: raw.latest_report_version,
      updated_at: iso(raw.updated_at),
      started_at: iso(raw.started_at),
      stage_started_at: iso(raw.stage_started_at),
      waited_ms: raw.waited_ms,
      audio_s: raw.audio_s,
      progress_next: raw.progress_next,
      stage_expected_s: raw.stage_expected_s,
      flags: {
        transcript_ready: raw.transcript_ready,
        speaker_confirmed: raw.speaker_confirmed,
        rating_submitted: raw.rating_submitted,
      },
    } as unknown as Parameters<typeof detailToDoc>[0]);
    expect({ ...live, uid: "" }).toEqual(rest); // REST detail carries no uid
    expect(failureView(live)).toEqual(failureView(rest));
    if (raw.error_kind === "transient") expect(failureView(live).action).toBe("retry");
    if (raw.error_kind === "user_file") expect(failureView(live).action).toBe("upload_different");
  });

  it("forwards listener errors such as permission-denied (another user's doc)", async () => {
    const sid = nextId();
    await put(sid, { ...base, uid: "someone-else", state: "created" });
    const got = await first(sid);
    got.off();
    expect(got.doc).toBeUndefined();
    expect(got.error).toMatchObject({ code: "permission-denied" });
  });

  it.each([{ state: "unknown" }, { progress: "40" }, { updated_at: "unknown" }])("forwards malformed status documents (%j) to the error callback", async (malformed) => {
    const sid = nextId();
    await put(sid, withUid({ ...base, state: "created", ...malformed }));
    const got = await first(sid);
    got.off();
    expect(got.doc).toBeUndefined();
    expect(got.error?.message).toBe("Invalid session status document.");
  });

  it("stops delivering after unsubscribe", async () => {
    const sid = nextId();
    await put(sid, withUid({ ...base, state: "created" }));
    const onStatus = vi.fn();
    const off = listener().subscribe(sid, onStatus, vi.fn());
    await vi.waitFor(() => expect(onStatus).toHaveBeenCalledTimes(1), { timeout: 10_000 });
    off();
    await put(sid, withUid({ ...base, state: "uploading" }));
    await new Promise((r) => setTimeout(r, 500));
    expect(onStatus).toHaveBeenCalledTimes(1);
  });
});
