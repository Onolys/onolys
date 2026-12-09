/** Advisory client pre-checks. The server stays authoritative. */
import { ApiError } from "../../api/errors";
import { ApiErrorCode, messageFor } from "../../api/errorCodes";
import type { UploadLimits } from "../../api/types";
import { formatMinutes, formatUploadTypes } from "../../api/uploadLimits";
import { TRANSCRIPT_FILE_EXTENSIONS } from "../../constants";

const /** Explain that short recordings can make global scores unreliable while still allowing upload. */ shortWarning = (l: UploadLimits) =>
  `This recording is under ${formatMinutes(l.short_warning_s)} minutes. Global scores can be unreliable on short sessions.`;

export interface PrecheckResult {
  blocked: string | null;
  warning: string | null;
}

export interface FileInfo {
  name: string;
  size: number;
  type: string;
}

/** Lowercase the suffix for allowlist checks and use an empty value for names without a dot. */
export function fileExtension(name: string): string {
  const i = name.lastIndexOf(".");
  return i < 0 ? "" : name.slice(i + 1).toLowerCase();
}

/** Blocks/warns per the served limits. No limits (not loaded, request failed) = skip: the server decides. */
export function checkFile(
  file: FileInfo,
  durationSeconds?: number | null,
  limits?: UploadLimits | null,
): PrecheckResult {
  if (!limits) return { blocked: null, warning: null };
  if (file.size > limits.max_bytes) return { blocked: messageFor(ApiErrorCode.AUDIO_TOO_LARGE, { limits }), warning: null };
  // By extension or by MIME: browsers report webm audio inconsistently (webm often arrives as video), so a
  // served extension alone is enough.
  const typeOk =
    limits.extensions.includes(fileExtension(file.name)) || limits.mime_types.includes(file.type.toLowerCase());
  if (!typeOk) return { blocked: messageFor(ApiErrorCode.UNSUPPORTED_AUDIO, { limits }), warning: null };
  if (typeof durationSeconds === "number" && Number.isFinite(durationSeconds)) {
    if (durationSeconds > limits.max_duration_s) return { blocked: messageFor(ApiErrorCode.AUDIO_TOO_LONG, { audioDurationLimit: limits.max_duration_s }), warning: null };
    if (durationSeconds < limits.short_warning_s) return { blocked: null, warning: shortWarning(limits) };
  }
  return { blocked: null, warning: null };
}

/** Duration from audio metadata; `null` when the browser cannot read it (checks then stay silent). */
export function readDuration(file: Blob, timeoutMs = 5000): Promise<number | null> {
  return new Promise((resolve) => {
    if (typeof URL.createObjectURL !== "function") return resolve(null);
    const url = URL.createObjectURL(file);
    const audio = new Audio();
    let done = false;
    const finish = (v: number | null) => {
      if (done) return;
      done = true;
      clearTimeout(timer);
      audio.removeAttribute("src");
      URL.revokeObjectURL(url);
      resolve(v);
    };
    const timer = setTimeout(() => finish(null), timeoutMs);
    audio.preload = "metadata";
    audio.onloadedmetadata = () => finish(Number.isFinite(audio.duration) ? audio.duration : null);
    audio.onerror = () => finish(null);
    audio.src = url;
  });
}

/**
 * The cheap server rules, run before a session is created: not empty, and json must parse. Throws the
 * ApiError the server would answer with (same codes, so the same card). The server stays authoritative.
 */
export async function validateTranscriptFile(file: Blob & { name?: string }): Promise<void> {
  const reject = (code: typeof ApiErrorCode.EMPTY_TRANSCRIPT | typeof ApiErrorCode.TRANSCRIPT_INVALID) => new ApiError(422, code, [{ code, message: code }]);
  const text = await file.text();
  if (!text.trim()) throw reject(ApiErrorCode.EMPTY_TRANSCRIPT);
  if (fileExtension(file.name ?? "") === "json") {
    try {
      JSON.parse(text);
    } catch {
      throw reject(ApiErrorCode.TRANSCRIPT_INVALID);
    }
  }
}

/** Reject unsupported transcript suffixes and check the file size when the server limits are available. */
export function checkTranscript(file: FileInfo, limits?: UploadLimits): PrecheckResult {
  if (limits && file.size > limits.transcript_max_bytes) {
    return { blocked: messageFor(ApiErrorCode.TRANSCRIPT_TOO_LARGE, { limits }), warning: null };
  }
  if (!TRANSCRIPT_FILE_EXTENSIONS.includes(fileExtension(file.name))) {
    return { blocked: `Upload a ${formatUploadTypes(TRANSCRIPT_FILE_EXTENSIONS)} transcript file.`, warning: null };
  }
  return { blocked: null, warning: null };
}
