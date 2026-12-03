/** Map internal eval session IDs to their display names. */
export type SessionLabels = Record<string, string>;
export const /** Resolve a stored session ID to the display name supplied with the comparison. */ sessionLabel = (labels: SessionLabels, sessionId: string): string => labels[sessionId];
