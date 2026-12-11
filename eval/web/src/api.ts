import { ApiErrorCode } from '../../../onolys/web/src/api/errorCodes';
import createClient, { type RequestBodyOption } from 'openapi-fetch';
import { createCompareApi } from './compare/compareApi';
import { AUDIO_NAME_PATTERN, SIGNED_RECORDING_PUT_TIMEOUT_MS } from './constants';
import { MAX_GOLD_BYTES, MAX_UPLOAD_BYTES } from './generated/metadata';
import type { components, paths } from './generated/schema';
import { responseData } from './responseData';
import { withRequestDeadline } from './requestDeadline';

type Schema = components['schemas'];
type OptionsQuery = NonNullable<paths['/v1/options']['get']['parameters']['query']>;
export type Mode = NonNullable<OptionsQuery['mode']>;
export type ModelKind = Schema['ModelOption']['kind'];
export type EngineOption = Schema['EngineOption'];
export type Selection = Schema['ComboSelection'];
export type Combo = Schema['Combo'];
export type ModelOption = Schema['ModelOption'];
export type Options = Schema['OptionsResponse'];
export type DatasetMetadata = Schema['DatasetMetadata'];
export type SourceMedia = NonNullable<DatasetMetadata['source_media']>[number];
export type TranscriptOrigin = NonNullable<DatasetMetadata['transcript_origin']>;
export type DatasetError = Schema['DatasetError'];
export type Dataset = Schema['DatasetDetail'];
export type Upload = Schema['UploadResponse'];
export type CodedSpan = NonNullable<RunInput['coded_span']>;

type MultipartUpload = paths['/v1/uploads']['post']['requestBody']['content']['multipart/form-data'];
/** Form state carries a parsed span until the multipart serializer encodes it. */
export interface UploadInput extends Omit<MultipartUpload, 'coded_span' | 'change_goal' | 'language'> {
  change_goal: string;
  language: string;
  coded_span?: CodedSpan;
}
export type RunStatus = Schema['RunSummary']['status'];
export type RunSummary = Schema['RunSummary'];
export type RunUnit = Schema['RunUnit'];
export type RunDetail = Schema['RunDetail'];
export type RunInput = RequestBodyOption<paths['/v1/runs']['post']>['body'] & Pick<RunSummary, 'input' | 'repeats'> & {
  selection: Selection;
};
export type LaunchResult = Schema['LaunchResult'];
export type RerunResult = Schema['RerunResult'];
export type DuplicateRun = Schema['DuplicateRun'];
export type EngineChangelog = Schema['ChangelogResponse'];
export type EvalApi = ReturnType<typeof createEvalApi>;

const /** Use nonblank strings from the error body as written. */ text = (value: unknown) => typeof value === 'string' && value.trim() ? value : undefined;
/** Message from an error body `{error:{code,message}}` (the registry text); otherwise a generic text with the status. */
export function errorText(body: unknown, status: number): string {
  const b = (body && typeof body === 'object' ? body : {}) as { error?: { message?: unknown } };
  return text(b.error?.message) ?? `Request failed (${status}). Please try again.`;
}
/** Carry the HTTP status and optional backend code so callers can react to specific failures. */
export class ApiError extends Error {
  readonly status: number;
  readonly code?: string;
  constructor(message: string, status: number, code?: string) { super(message); this.name = 'ApiError'; this.status = status; this.code = code; }
}
/** Carry the existing run matches so the launch form can offer to reuse them. */
export class DuplicateRunsError extends ApiError {
  constructor(readonly matches: DuplicateRun[]) {
    super('Duplicate runs', 409, ApiErrorCode.CONFLICT);
  }
}
/** Build the eval client with structured HTTP errors and a separate transport for signed recording uploads. */
export function createEvalApi(base: string, fetcher: typeof fetch, storageFetch: typeof fetch = (input, init) => fetch(input, init)) {
  const baseUrl = new URL(base || '/', globalThis.location?.href).href.replace(/\/$/, '');
  const client = createClient<paths>({ baseUrl, fetch: fetcher });
  client.use({ async onResponse({ response }) {
    if (response.ok) return;
    const body = await response.json().catch(() => null);
    const detail = body?.error;
    if (response.status === 409 && detail?.code === ApiErrorCode.CONFLICT && Array.isArray(detail.matches)) {
      throw new DuplicateRunsError(detail.matches);
    }
    throw new ApiError(errorText(body, response.status), response.status, typeof detail?.code === 'string' ? detail.code : undefined);
  } });

  // Only retain pending attempts for this form object. Completed attempts can be collected.
  const pending = new WeakMap<UploadInput, Schema['AudioUploadResponse'] & { written: boolean }>();
  const recordingRequest = async <T>(request: () => Promise<T>, stage: 'prepare' | 'complete') => {
    try {
      return await request();
    } catch (error) {
      const message = `Could not ${stage} the recording upload.`;
      if (error instanceof ApiError) {
        throw new ApiError(`${message} ${error.message}`, error.status, error.code);
      }
      throw new Error(`${message} Retry the upload.`, { cause: error });
    }
  };
  return {
    ...createCompareApi(client),
    me: () => responseData(client.GET('/v1/me')),
    engineChangelog: (after: number, upto: number, signal?: AbortSignal) =>
      responseData(client.GET('/v1/engine/changelog', { params: { query: { after, upto } }, signal })),
    runs: (signal?: AbortSignal) => responseData(client.GET('/v1/runs', { signal })),
    run: (run_id: string, signal?: AbortSignal) =>
      responseData(client.GET('/v1/runs/{run_id}', { params: { path: { run_id } }, signal })),
    output: (run_id: string, unit_id: string, signal?: AbortSignal) =>
      responseData(client.GET('/v1/runs/{run_id}/units/{unit_id}/output', { params: { path: { run_id, unit_id } }, signal })),
    cancel: (run_id: string) =>
      responseData(client.POST('/v1/runs/{run_id}/cancel', { params: { path: { run_id } } })),
    deleteRun: (run_id: string, signal?: AbortSignal) =>
      responseData(client.POST('/v1/runs/{run_id}/delete', { params: { path: { run_id } }, body: { confirm_run_id: run_id }, signal })),
    rerun: (run_id: string) =>
      responseData(client.POST('/v1/runs/{run_id}/rerun', { params: { path: { run_id } } })),
    options: (mode: Mode, upload_id?: string) =>
      responseData(client.GET('/v1/options', { params: { query: { mode, upload_id } } })),
    datasets: () => responseData(client.GET('/v1/datasets')),
    dataset: (dataset_id: string) =>
      responseData(client.GET('/v1/datasets/{dataset_id}', { params: { path: { dataset_id } } })),
    datasetPreview: (dataset_id: string, signal?: AbortSignal) =>
      responseData(client.GET('/v1/datasets/{dataset_id}/preview', { params: { path: { dataset_id } }, signal })),
    upload: async (input: UploadInput): Promise<Upload> => {
      if (!AUDIO_NAME_PATTERN.test(input.file.name)) {
        return responseData(client.POST('/v1/uploads', {
          body: { ...input, coded_span: input.coded_span ? JSON.stringify(input.coded_span) : undefined },
          bodySerializer(values) {
            const form = new FormData();
            for (const [field, value] of Object.entries(values)) {
              if (value !== undefined) form.set(field, value);
            }
            return form;
          },
        }));
      }

      if (input.file.size > MAX_UPLOAD_BYTES) {
        throw new Error(`Recordings must be at most ${MAX_UPLOAD_BYTES / 1024 ** 2} MiB.`);
      }
      let saved = pending.get(input);
      if (!saved) {
        if (input.gold && input.gold.size > MAX_GOLD_BYTES) {
          throw new Error(`Gold file must be at most ${MAX_GOLD_BYTES / 1024 ** 2} MiB.`);
        }
        let gold: unknown;
        try { gold = input.gold ? JSON.parse(await input.gold.text()) : undefined; }
        catch { throw new Error('Gold file must contain valid JSON.'); }
        const started = await recordingRequest(() => responseData(client.POST('/v1/uploads/audio', { body: {
          filename: input.file.name, content_type: input.file.type, size: input.file.size,
          change_goal: input.change_goal, language: input.language, coded_span: input.coded_span, gold,
        } })), 'prepare');
        saved = { ...started, written: false };
        pending.set(input, saved);
      }
      if (!saved.written) {
        let response: Response;
        try {
          const { url, method, headers } = saved.upload;
          response = await withRequestDeadline(signal => storageFetch(url, { method, headers, body: input.file, credentials: 'omit', signal }), {
            timeoutMs: SIGNED_RECORDING_PUT_TIMEOUT_MS,
            timeoutReason: () => new DOMException('The recording upload timed out. Retry to send the recording again.', 'TimeoutError'),
          });
        } catch (error) {
          if (error instanceof DOMException && error.name === 'TimeoutError') throw error;
          throw new Error('Could not send the recording to storage. Check your connection and storage CORS configuration, then retry.');
        }
        // A lost PUT response may already have created the object. The server checks
        // the object before completing; the signed precondition prevents overwrites.
        if (!response.ok && response.status !== 412) {
          if (response.status === 403) pending.delete(input);
          throw new Error(response.status === 403
            ? 'Storage upload permission expired or was denied. Retry to prepare a new upload.'
            : `Could not send the recording to storage (${response.status}). Retry the upload.`);
        }
        saved.written = true;
      }
      try {
        const upload_id = saved.upload_id;
        const completed = await recordingRequest(() => responseData(client.POST(
          '/v1/uploads/{upload_id}/complete', { params: { path: { upload_id } } },
        )), 'complete');
        pending.delete(input);
        return completed;
      } catch (error) {
        if (error instanceof ApiError && (error.status === 409 || error.status === 422)) pending.delete(input);
        throw error;
      }
    },
    getUpload: (upload_id: string, signal?: AbortSignal) =>
      responseData(client.GET('/v1/uploads/{upload_id}', { params: { path: { upload_id } }, signal })),
    speakers: (upload_id: string, clinician_speaker: string) =>
      responseData(client.POST('/v1/uploads/{upload_id}/speakers', {
        params: { path: { upload_id } }, body: { clinician_speaker },
      })),
    start: (input: RunInput) => responseData(client.POST('/v1/runs', { body: input })),
  };
}
