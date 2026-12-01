/** Elapsed milliseconds as `m:ss`, or with abbreviated units. */
export function formatElapsed(ms: number, style: "clock" | "units" = "clock"): string {
  const total = Number.isFinite(ms) ? Math.max(0, Math.floor(ms / 1000)) : 0;
  const m = Math.floor(total / 60);
  const s = total % 60;
  if (style === "units") {
    const h = Math.floor(m / 60);
    return h ? `${h}h ${m % 60}m` : `${m}m ${s}s`;
  }
  return `${m}:${String(s).padStart(2, "0")}`;
}

/** A reset timestamp as a short local clock time with its time zone ("9:00 AM PST"); undefined when unparseable. */
export function formatResetTime(iso: string | undefined): string | undefined {
  if (!iso) return undefined;
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return undefined;
  return d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit", timeZoneName: "short" });
}

/** A date as the person's own locale and time zone render it ("Nov 24, 2026"): the one format the report and the version list share. `time` adds the clock time. Unparseable input comes back as given. */
export function formatDate(iso: string, opts: { locale?: string; timeZone?: string; time?: boolean } = {}): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  if (opts.time) return d.toLocaleString(opts.locale, { timeZone: opts.timeZone });
  return d.toLocaleDateString(opts.locale, { year: "numeric", month: "short", day: "numeric", timeZone: opts.timeZone });
}
