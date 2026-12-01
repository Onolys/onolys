import type { DatasetMetadata, SourceMedia, TranscriptOrigin } from './api';

const MEDIA_LABEL: Record<SourceMedia, string> = { video: 'Video', audio: 'Audio', transcript: 'transcript' };
const MITI_LABEL = 'MITI version';
const MEDIA_ORDER: SourceMedia[] = ['video', 'audio', 'transcript'];
const ORIGIN_LABEL: Record<TranscriptOrigin, string> = {
  human: 'human', auto_captions: 'auto captions',
};

/** Short phrase for what the ORIGINAL source offers, e.g. "Video + audio + transcript". */
export function originalMedia(media: SourceMedia[] = []): string {
  const present = MEDIA_ORDER.filter(m => media.includes(m));
  if (present.length === 0) return 'unknown';
  if (present.length === 1 && present[0] === 'transcript') return 'Transcript only (no audio)';
  return present.map((m, i) => (i === 0 ? MEDIA_LABEL[m] : MEDIA_LABEL[m].toLowerCase())).join(' + ');
}

export type SourceField = { label: string; value: string };
type SourceInput = Partial<Pick<DatasetMetadata,
  'source_media' | 'transcript_origin' | 'labels_summary' | 'miti_version' | 'label_scheme' | 'language'>>;
/** Label/value pairs: Original / Transcript origin / Labels / MITI version / Scheme / Language. */
export function sourceFields(d: SourceInput): SourceField[] {
  const fields: SourceField[] = [{ label: 'Original', value: originalMedia(d.source_media) }];
  if (d.transcript_origin) fields.push({ label: 'Transcript', value: ORIGIN_LABEL[d.transcript_origin] });
  if (d.labels_summary) fields.push({ label: 'Labels', value: d.labels_summary });
  if (d.miti_version === null) fields.push({ label: MITI_LABEL, value: 'Not MITI-coded' });
  else if (d.miti_version) fields.push({ label: MITI_LABEL, value: `MITI ${d.miti_version}` });
  if (d.label_scheme) fields.push({ label: 'Scheme', value: d.label_scheme });
  if (d.language && !d.language.toLowerCase().startsWith('en')) fields.push({ label: 'Language', value: d.language });
  return fields;
}

/** One-line description of the same fields; the MITI value stands alone. */
export function sourceLine(d: SourceInput): string {
  return sourceFields(d).map(f => f.label === MITI_LABEL ? f.value : `${f.label}: ${f.value}`).join(' · ');
}
