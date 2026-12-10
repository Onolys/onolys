/** Advisory client pre-checks. The server stays authoritative. */
import { ApiErrorCode, messageFor } from "../../api/errorCodes";
import type { UploadLimits } from "../../api/types";
import { formatMinutes } from "../../api/uploadLimits";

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
