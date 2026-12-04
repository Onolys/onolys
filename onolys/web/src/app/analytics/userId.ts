/** Hash the account key for analytics without exposing it to the tag. */
export async function hashAnalyticsUserId(uid: string): Promise<string | undefined> {
  try {
    const subtle = globalThis.crypto?.subtle;
    if (!subtle) return undefined;
    const input = new TextEncoder().encode(`onolys-ga:${uid}`);
    const digest = await subtle.digest("SHA-256", input);
    return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, "0")).join("");
  } catch {
    return undefined;
  }
}
