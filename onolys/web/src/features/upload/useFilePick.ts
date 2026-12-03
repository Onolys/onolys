/** Shared file pick with source-specific advisory pre-checks. */
import { useCallback, useRef, useState } from "react";
import type { UploadLimits } from "../../api/types";
import { checkFile, checkTranscript, readDuration, type PrecheckResult } from "./precheck";

export interface FilePick {
  file: File | null;
  check: PrecheckResult | null;
  /** The duration read is still running: the file cannot be submitted yet. */
  checking: boolean;
  /** Latest pick wins: a slower read of an earlier file never overwrites a newer check. */
  pick: (f: File | undefined) => Promise<void>;
  /** The file is usable: checked and not blocked. */
  ready: boolean;
}

/** Check the current selection and use only the latest file's duration when audio metadata arrives. */
export function useFilePick(kind: "audio" | "transcript", limits?: UploadLimits): FilePick {
  const [file, setFile] = useState<File | null>(null);
  const [duration, setDuration] = useState<number | null>(null);
  const [checking, setChecking] = useState(false);
  const latest = useRef(0);

  const pick = useCallback(async (f: File | undefined) => {
    const id = ++latest.current;
    setFile(f ?? null);
    setDuration(null);
    setChecking(false);
    if (!f || kind === "transcript" || checkFile(f, null, limits).blocked) return;
    setChecking(true);
    const seconds = await readDuration(f);
    if (latest.current !== id) return; // a newer pick owns the state now
    setDuration(seconds);
    setChecking(false);
  }, [kind, limits]);

  const check = file && (kind === "transcript" ? checkTranscript(file, limits) : checkFile(file, duration, limits));
  return { file, check, checking, pick, ready: !checking && check !== null && check.blocked === null };
}
