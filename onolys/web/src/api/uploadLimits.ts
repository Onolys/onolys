import type { UploadLimits } from "./types";

const BYTES_PER_KB = 1024;
const BYTES_PER_MB = BYTES_PER_KB * 1024;

const /** Use US number formatting with at most one decimal place in file size and duration labels. */ shortNumber = (value: number) => value.toLocaleString("en-US", { maximumFractionDigits: 1 });

/** Show a byte count in MB, KB, or bytes using the largest applicable unit. */
export function formatUploadSize(bytes: number): string {
  if (bytes >= BYTES_PER_MB) return `${shortNumber(bytes / BYTES_PER_MB)} MB`;
  if (bytes >= BYTES_PER_KB) return `${shortNumber(bytes / BYTES_PER_KB)} KB`;
  return `${shortNumber(bytes)} bytes`;
}

export const /** Convert seconds to minutes with at most one decimal place for limit messages. */ formatMinutes = (seconds: number): string => shortNumber(seconds / 60);

/** Join allowed types with commas and put “or” before the final choice. */
export function formatUploadTypes(types: readonly string[]): string {
  return types.length < 2 ? types.join("") : `${types.slice(0, -1).join(", ")} or ${types.at(-1)}`;
}

/** Build a file-picker filter from dot-prefixed extensions and MIME types. */
export function fileAccept(extensions: readonly string[], mimeTypes: readonly string[] = []): string {
  return [...extensions.map((extension) => `.${extension}`), ...mimeTypes].join(",");
}

/** Leave the file picker unrestricted until the server supplies audio extensions and MIME types. */
export function audioAccept(limits?: UploadLimits): string | undefined {
  return limits ? fileAccept(limits.extensions, limits.mime_types) : undefined;
}

/** Summarize the maximum file size and the recommended recording length range. */
export function limitsNote(limits: UploadLimits): string {
  return `up to ${formatUploadSize(limits.max_bytes)}, ${formatMinutes(limits.short_warning_s)} to ${formatMinutes(limits.max_duration_s)} minutes`;
}
