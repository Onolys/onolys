/**
 * New session: choose a recording, save the change goal, then upload.
 * The recording runs through the app-level uploader.
 */
import { Button, Input, Notice, Select, H1, NOTE, PAGE, Field } from "@ds";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type DragEvent } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { unwrap } from "../../api/client";
import { ApiError, describeError } from "../../api/errors";
import { ApiErrorCode, hasErrorCode, messageFor } from "../../api/errorCodes";
import { useApiClient } from "../../api/useApiClient";
import { reasonForError, track } from "../../app/analytics";
import { goalIssue as goalBlocker, goalIssueFromApi } from "../session/goal";
import { saveGoal, SetupFields } from "../session/SetupFields";
import { USAGE_KEY, useUsage } from "../usage/useUsage";
import { blockingPeriod, formatBlockingReset, formatResetDate } from "../usage/usage";
import { CodedSpanFields } from "./CodedSpanFields";
import { codedSpanBody, codedSpanIssue, codedSpanIssueFromApi } from "./codedSpan";
import { ErrorCard } from "../../api/ErrorCard";
import { DEFAULT_LANGUAGE, LANGUAGES } from "./config";
import { FileNotices } from "./FileNotices";
import { audioAccept, formatMinutes, formatUploadTypes, limitsNote } from "../../api/uploadLimits";
import { prepareUpload } from "./startUpload";
import { getJob } from "./uploader";
import { useFilePick } from "./useFilePick";
import { useUploadLimits } from "../../api/useUploadLimits";
import { sessionPath } from "../../constants";

/** A 4xx the user must fix in the input (not auth, rate limit or a timeout, which a retry can clear). */
function isTerminalPrepareError(e: unknown): boolean {
  return e instanceof ApiError && e.status >= 400 && e.status < 500 && ![401, 403, 408, 409, 425, 429].includes(e.status);
}

/** Collect the recording, change goal, and optional excerpt before starting the session. */
export function NewSessionPage() {
  const client = useApiClient();
  const limits = useUploadLimits();
  const queryClient = useQueryClient();
  const usage = useUsage();
  const blocking = blockingPeriod(usage.isError ? undefined : usage.data, "eval");
  const refreshUsage = () => void queryClient.invalidateQueries({ queryKey: USAGE_KEY });
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const from = params.get("from");

  const filePick = useFilePick(limits);
  const { file, pick } = filePick;
  const [language, setLanguage] = useState<string>(DEFAULT_LANGUAGE);
  const [typedTitle, setTypedTitle] = useState<string | null>(null);
  const [goal, setGoal] = useState("");
  const [goalIssue, setGoalIssue] = useState<string | undefined>();
  const [spanStart, setSpanStart] = useState("");
  const [spanEnd, setSpanEnd] = useState("");
  // Session ids whose final no-rating card is already stored (a retry must not PUT again).
  const goalSaved = useRef(new Set<string>());
  // The session whose goal is stored: the field locks so a later edit can't be silently dropped.
  const [savedId, setSavedId] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  // One Idempotency-Key per form instance; a changed body needs a new key (and a new session).
  const created = useRef<{ key: string; body: string; id: string } | null>(null);
  const formKey = useRef(globalThis.crypto.randomUUID());

  const previous = useQuery({
    queryKey: ["session", from],
    enabled: from !== null,
    queryFn: async () => unwrap(await client.GET("/sessions/{id}", { params: { path: { id: from ?? "" } } })),
  });
  const title = typedTitle ?? previous.data?.title ?? "";

  // Set synchronously on submit: `isPending` lags a render, so a fast double-click got through.
  const submitting = useRef(false);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const submit = useMutation({
    mutationFn: async (f: File) => {
      const trimmed = title.trim();
      const codedSpan = codedSpanBody(spanStart, spanEnd);
      const body = { language, ...(trimmed ? { title: trimmed } : {}), ...(codedSpan ? { coded_span: codedSpan } : {}) };
      const bodyKey = JSON.stringify(body);
      if (!created.current || created.current.body !== bodyKey) {
        const key = created.current ? globalThis.crypto.randomUUID() : formKey.current;
        try {
          const res = unwrap(
            await client.POST("/sessions", { body, params: { header: { "Idempotency-Key": key } } }),
          );
          created.current = { key, body: bodyKey, id: res.session.id };
        } catch (error) {
          track("session_create", { outcome: "error", reason: reasonForError(error) });
          throw error;
        }
        track("session_create", { outcome: "success" });
      }
      const id = created.current.id;
      if (!goalSaved.current.has(id)) {
        try {
          await saveGoal(client, id, goal);
        } catch (error) {
          track("goal_save", { outcome: "error", reason: reasonForError(error) });
          throw error;
        }
        goalSaved.current.add(id);
        setSavedId(id);
        track("goal_save", { outcome: "success" });
      }
      try {
        await prepareUpload(client, id, f, {
          onInitialOutcome: (stage, errorCode) => {
            if (errorCode) track(stage, { outcome: "error", reason: reasonForError(errorCode) });
            else track(stage, { outcome: "success" });
          },
          onCompleteSettled: refreshUsage,
        });
      } catch (e) {
        if (isTerminalPrepareError(e)) {
          // The input must change: drop the half-made session (best effort) so no orphan is left, and start clean.
          try {
            await client.DELETE("/sessions/{id}", { params: { path: { id } } });
          } catch {
            /* the server's stale check settles it */
          }
          created.current = null;
          formKey.current = globalThis.crypto.randomUUID(); // the old key would replay the deleted session
          goalSaved.current.delete(id);
          setSavedId(null);
        }
        throw e;
      }
      return id;
    },
    onSuccess: (id) => {
      void getJob(id)?.start(); // the upload runs app-level even if the form is gone
      if (mounted.current) void navigate(sessionPath(id));
    },
    onError: (e) => {
      submitting.current = false;
      if (e instanceof ApiError && hasErrorCode(e, ApiErrorCode.RATING_INVALID)) {
        setGoalIssue(goalIssueFromApi(e) ?? "Check this field.");
      }
    },
  });

  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setDragging(false);
    if (!blocking) void pick(e.dataTransfer.files[0]);
  };

  const invalidGoal = submit.error instanceof ApiError && hasErrorCode(submit.error, ApiErrorCode.RATING_INVALID);
  const invalidSpan = submit.error instanceof ApiError && hasErrorCode(submit.error, ApiErrorCode.INVALID_CODED_SPAN);
  const capError = hasErrorCode(submit.error, ApiErrorCode.MONTHLY_CAP_REACHED);
  const resetsAt = capError ? formatResetDate(usage.data?.eval.month.resets_at) : undefined;
  const err = submit.error && !invalidGoal && !invalidSpan ? describeError(submit.error, { limits, resetsAt }) : null;
  const goalOk = goalBlocker(goal) === undefined;
  const spanBlocker = codedSpanIssue(spanStart, spanEnd, limits);
  const spanMessage = spanBlocker ?? (invalidSpan ? codedSpanIssueFromApi(submit.error as ApiError) : undefined);
  const canSubmit = !blocking && filePick.ready && goalOk && spanBlocker === undefined && !submit.isPending;

  return (
    <div className={PAGE}>
      <h1 className={H1}>New session</h1>
      <form
        className="grid max-w-xl grid-cols-1 gap-4 break-words"
        onSubmit={(e) => {
          e.preventDefault();
          if (file && canSubmit && !submitting.current) {
            submitting.current = true;
            submit.mutate(file);
          }
        }}
      >
        {blocking && !capError ? (
          <Notice>{messageFor(ApiErrorCode.MONTHLY_CAP_REACHED, { resetsAt: formatBlockingReset(blocking) })}</Notice>
        ) : null}
        <div
          data-dragging={dragging || undefined}
          className="grid gap-2 rounded-md border-2 border-dashed border-border p-4 data-[dragging]:border-primary"
          onDragOver={(e) => {
            e.preventDefault();
            if (!blocking) setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
        >
          <Field label="Audio recording">
            {(id) => (
              <Input
                id={id}
                type="file"
                disabled={blocking !== null}
                accept={audioAccept(limits)}
                onChange={(e) => void pick(e.target.files?.[0])}
              />
            )}
          </Field>
          <p className={NOTE}>
            {`Choose an audio recording${limits ? ` in ${formatUploadTypes(limits.extensions)} format, ${limitsNote(limits)}` : ""}.`}
          </p>
          {file ? <p className={NOTE}>{file.name}</p> : null}
        </div>

        <FileNotices pick={filePick} />

        <Field label="Language">
          {(id) => (
            <Select id={id} value={language} onChange={(e) => setLanguage(e.target.value)}>
              {LANGUAGES.map((l) => (
                <option key={l.value} value={l.value}>
                  {l.label}
                </option>
              ))}
            </Select>
          )}
        </Field>

        <Field label="Title (optional)">
          {(id) => <Input id={id} type="text" maxLength={limits?.session_title_max_chars} value={title} onChange={(e) => setTypedTitle(e.target.value)} />}
        </Field>

        <SetupFields
          goal={goal}
          disabled={savedId !== null}
          onGoal={(v) => {
            setGoal(v);
            setGoalIssue(undefined);
          }}
          issue={invalidGoal ? goalIssue : undefined}
        />

        <CodedSpanFields
          start={spanStart}
          end={spanEnd}
          onStart={(v) => {
            setSpanStart(v);
            if (invalidSpan) submit.reset();
          }}
          onEnd={(v) => {
            setSpanEnd(v);
            if (invalidSpan) submit.reset();
          }}
          disabled={submit.isPending || savedId !== null}
          issue={spanStart.trim() || spanEnd.trim() ? spanMessage : undefined}
          maxMinutes={limits ? formatMinutes(limits.coded_max_duration_s) : undefined}
        />

        {err ? <ErrorCard code={err.code} message={err.message} reference={err.requestId} /> : null}

        <div>
          <Button type="submit" disabled={!canSubmit}>
            {submit.isPending ? "Starting…" : "Start"}
          </Button>
        </div>
      </form>
    </div>
  );
}
