import type { UploadLimits } from "./types";

const BYTES_PER_KB = 1024;
const BYTES_PER_MB = BYTES_PER_KB * 1024;

const shortNumber = (value: number) => value.toLocaleString("en-US", { maximumFractionDigits: 1 });

export function formatUploadSize(bytes: number): string {
  if (bytes >= BYTES_PER_MB) return `${shortNumber(bytes / BYTES_PER_MB)} MB`;
  if (bytes >= BYTES_PER_KB) return `${shortNumber(bytes / BYTES_PER_KB)} KB`;
  return `${shortNumber(bytes)} bytes`;
}

export const formatMinutes = (seconds: number): string => shortNumber(seconds / 60);

export function formatUploadTypes(types: readonly string[]): string {
  return types.length < 2 ? types.join("") : `${types.slice(0, -1).join(", ")} or ${types.at(-1)}`;
}

export function fileAccept(extensions: readonly string[], mimeTypes: readonly string[] = []): string {
  return [...extensions.map((extension) => `.${extension}`), ...mimeTypes].join(",");
}

export function audioAccept(limits?: UploadLimits): string | undefined {
  return limits ? fileAccept(limits.extensions, limits.mime_types) : undefined;
}

export function limitsNote(limits: UploadLimits): string {
  return `up to ${formatUploadSize(limits.max_bytes)}, ${formatMinutes(limits.short_warning_s)} to ${formatMinutes(limits.max_duration_s)} minutes`;
}
