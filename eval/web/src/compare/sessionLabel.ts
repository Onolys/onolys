/** Map internal eval session IDs to their display names. */
export type SessionLabels = Record<string, string>;
export const sessionLabel = (labels: SessionLabels, sessionId: string): string => labels[sessionId];
