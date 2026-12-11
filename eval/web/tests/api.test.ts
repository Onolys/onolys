import { describe, expect, it, vi } from 'vitest';
import { ApiError, createEvalApi } from '@/api';
import { SIGNED_RECORDING_PUT_TIMEOUT_MS } from '@/constants';

function requestPath([input]: Parameters<typeof fetch>): string {
  const url = new URL((input as Request).url);
  return url.pathname + url.search;
}

describe('eval API', () => {
  it.each(['txt', 'json'])('sends .%s and gold as multipart without a JSON content type and encodes IDs', async extension => {
    const fetcher = vi.fn<typeof fetch>(async () => new Response('{}'));
    const api = createEvalApi('https://eval-api/', fetcher);
    const file = new File(['input'], `input.${extension}`); const gold = new File(['gold'], 'gold.json');
    await api.upload({ file, gold, change_goal: 'Goal', language: 'en', coded_span: { start_turn: 0, end_turn: 5 } });
    const request = fetcher.mock.calls[0][0] as Request;
    expect(request.url).toBe('https://eval-api/v1/uploads');
    expect(request.headers.get('content-type')).toMatch(/^multipart\/form-data; boundary=/);
    const body = await request.formData();
    expect(body.get('file')).toMatchObject({ name: file.name, size: file.size });
    expect(body.get('gold')).toMatchObject({ name: gold.name, size: gold.size });
    expect(body.get('change_goal')).toBe('Goal'); expect(body.get('language')).toBe('en');
    expect(JSON.parse(String(body.get('coded_span')))).toEqual({ start_turn: 0, end_turn: 5 });
    await api.speakers('a/b', 'Real label');
    const speakerRequest = fetcher.mock.calls[1][0] as Request;
    expect(speakerRequest.url).toBe('https://eval-api/v1/uploads/a%2Fb/speakers');
    expect(await speakerRequest.json()).toEqual({ clinician_speaker: 'Real label' });
  });
  it('rejects unsuccessful responses with a usable message', async () => {
    const api = createEvalApi('', vi.fn().mockResolvedValue(new Response(JSON.stringify({ error: { code: 'bad', message: 'Choose a smaller span' } }), { status: 422 })));
    await expect(api.datasets()).rejects.toThrow('Choose a smaller span');
  });
});

describe('eval API errors', () => {
  const failing = (status: number, body: unknown) => createEvalApi('', vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status })));
  it('reads the registry code and message of an error body', async () => {
    const error = await failing(422, { error: { code: 'invalid_parameters', message: 'The request could not be run with this input.' } }).datasets().then(() => new ApiError('resolved', 0), (e: unknown) => e as ApiError);
    expect(error.message).toBe('The request could not be run with this input.');
    expect(error.code).toBe('invalid_parameters');
  });
  it('ignores a body without an error object, so request input is never echoed', async () => {
    const body = { detail: [{ type: 'string_too_long', loc: ['body', 'change_goal'], input: 'SECRET-GOAL-TEXT' }] };
    const error = await failing(422, body).datasets().then(() => new Error('resolved'), (e: unknown) => e as Error);
    expect(error.message).toBe('Request failed (422). Please try again.');
    expect(error.message).not.toContain('SECRET-GOAL-TEXT');
  });
  it('falls back to a generic message with the status', async () => {
    await expect(failing(502, { other: 1 }).datasets()).rejects.toThrow('Request failed (502). Please try again.');
  });
});

it('uses encoded saved-run, cancel, output and rerun endpoints with abort signals', async () => {
  const fetcher = vi.fn<typeof fetch>(async () => new Response('{}'));
  const api = createEvalApi('', fetcher); const controller = new AbortController(); const signal = controller.signal;
  await api.runs(signal); await api.run('a/b', signal); await api.output('a/b', 'u/v', signal); await api.cancel('a/b');
  await api.rerun('a/b');
  expect(fetcher.mock.calls.map(requestPath)).toEqual(['/v1/runs', '/v1/runs/a%2Fb', '/v1/runs/a%2Fb/units/u%2Fv/output', '/v1/runs/a%2Fb/cancel', '/v1/runs/a%2Fb/rerun']);
  controller.abort();
  expect((fetcher.mock.calls[2][0] as Request).signal.aborted).toBe(true);
  expect((fetcher.mock.calls[4][0] as Request).method).toBe('POST');
});

it('retains the HTTP status when a saved run is unavailable', async () => {
  const missing = createEvalApi('', vi.fn().mockResolvedValue(new Response('{}', { status: 404 })));
  await expect(missing.run('gone')).rejects.toMatchObject({ status: 404 });
});
it.each([['session.wav', 5], ['session.mp3', 5], ['session.m4a', 5], ['session.webm', 5], ['session.OGG', 5], ['session.wav', 300 * 1024 * 1024]])('uploads %s (%i bytes) directly without auth and preserves metadata', async (filename, size) => {
  const signed = { url: 'https://storage.googleapis.com/private/input', method: 'PUT', headers: { 'Content-Type': 'audio/wav', 'x-goog-if-generation-match': '0' } };
  const auth = vi.fn<typeof fetch>().mockResolvedValueOnce(new Response(JSON.stringify({ upload_id: 'large/id', status: 'awaiting_upload', upload: signed }))).mockResolvedValueOnce(new Response(JSON.stringify({ upload_id: 'large/id', status: 'transcribing' })));
  const raw = vi.fn<typeof fetch>().mockResolvedValue(new Response(null));
  const api = createEvalApi('', auth, raw);
  const file = new File(['audio'], filename, { type: 'audio/wav' }); Object.defineProperty(file, 'size', { value: size });
  const gold = new File(['{"test":true}'], 'gold.json');
  Object.defineProperty(gold, 'text', { value: async () => '{"test":true}' });
  const input = { file, gold, change_goal: 'Goal', language: 'en', coded_span: { start_turn: 0, end_turn: 5 } };
  expect(await api.upload(input)).toMatchObject({ status: 'transcribing' });
  expect(auth.mock.calls.map(requestPath)).toEqual(['/v1/uploads/audio', '/v1/uploads/large%2Fid/complete']);
  expect(await (auth.mock.calls[0][0] as Request).json()).toEqual({ filename, content_type: 'audio/wav', size: file.size, gold: { test: true }, change_goal: 'Goal', language: 'en', coded_span: input.coded_span });
  expect(raw).toHaveBeenCalledExactlyOnceWith(signed.url, { method: 'PUT', headers: signed.headers, body: file, credentials: 'omit', signal: expect.any(AbortSignal) });
});
it('retries completion without reuploading a successfully written recording', async () => {
  const auth = vi.fn<typeof fetch>().mockResolvedValueOnce(new Response(JSON.stringify({ upload_id: 'u', upload: { url: 'https://storage.googleapis.com/b/o', method: 'PUT', headers: {} } }))).mockResolvedValueOnce(new Response('{}', { status: 503 })).mockResolvedValueOnce(new Response('{"status":"transcribing"}'));
  const raw = vi.fn<typeof fetch>().mockResolvedValue(new Response(null)); const api = createEvalApi('', auth, raw);
  const file = new File(['a'], 'x.mp3');
  const input = { file, change_goal: 'g', language: 'en' };
  await expect(api.upload(input)).rejects.toMatchObject({
    message: 'Could not complete the recording upload. Request failed (503). Please try again.', status: 503,
  });
  await api.upload(input);
  expect(raw).toHaveBeenCalledTimes(1); expect(auth.mock.calls.map(requestPath)).toEqual(['/v1/uploads/audio', '/v1/uploads/u/complete', '/v1/uploads/u/complete']);
});

it('rejects audio over 300 MiB before starting an upload or calling storage', async () => {
  const auth = vi.fn<typeof fetch>(); const raw = vi.fn<typeof fetch>();
  const api = createEvalApi('', auth, raw); const file = new File(['audio'], 'x.mp3');
  Object.defineProperty(file, 'size', { value: 300 * 1024 * 1024 + 1 });
  await expect(api.upload({ file, change_goal: 'g', language: 'en' })).rejects.toThrow('300 MiB');
  expect(auth).not.toHaveBeenCalled(); expect(raw).not.toHaveBeenCalled();
});
it('handles a lost PUT response using the write-once conflict then completion', async () => {
  const auth = vi.fn<typeof fetch>().mockResolvedValueOnce(new Response(JSON.stringify({ upload_id: 'u', upload: { url: 'https://storage.googleapis.com/b/o', method: 'PUT', headers: {} } }))).mockResolvedValueOnce(new Response('{"status":"transcribing"}'));
  const raw = vi.fn<typeof fetch>().mockRejectedValueOnce(new TypeError('network')).mockResolvedValueOnce(new Response(null, { status: 412 }));
  const api = createEvalApi('', auth, raw); const file = new File(['audio'], 'x.mp3');
  const input = { file, change_goal: 'g', language: 'en' };
  await expect(api.upload(input)).rejects.toThrow('CORS');
  expect(auth.mock.calls.map(requestPath)).toEqual(['/v1/uploads/audio']);
  expect(await api.upload(input)).toMatchObject({ status: 'transcribing' });
  expect(auth.mock.calls.map(requestPath)).toEqual(['/v1/uploads/audio', '/v1/uploads/u/complete']); expect(raw).toHaveBeenCalledTimes(2);
});
it('restarts expired signed PUT attempts without sending storage failures through the auth gate', async () => {
  const target = { upload_id: 'u', upload: { url: 'https://storage.googleapis.com/b/o', method: 'PUT', headers: {} } };
  const auth = vi.fn<typeof fetch>().mockImplementation(async () => new Response(JSON.stringify(target)));
  const raw = vi.fn<typeof fetch>().mockImplementation(async () => new Response(null, { status: 403 }));
  const api = createEvalApi('', auth, raw); const file = new File(['a'], 'x.mp3');
  const input = { file, change_goal: 'g', language: 'en' };
  await expect(api.upload(input)).rejects.toThrow('permission expired'); await expect(api.upload(input)).rejects.toThrow('permission expired');
  expect(auth.mock.calls.map(requestPath)).toEqual(['/v1/uploads/audio', '/v1/uploads/audio']);
});

describe('signed recording upload failures', () => {
  const target = { upload_id: 'direct', upload: { url: 'https://storage.googleapis.com/b/o', method: 'PUT', headers: {} } };
  const input = () => ({
    file: new File(['audio'], 'session.mp3', { type: 'audio/mpeg' }), change_goal: 'Goal', language: 'en',
  });

  it.each([401, 403, 404, 409, 422, 500, 503])('reports a signed-start HTTP %i without transferring the recording', async status => {
    const auth = vi.fn<typeof fetch>().mockImplementation(async () => new Response('{"error":{"message":"Test reason","code":"upload_error"}}', { status }));
    const raw = vi.fn<typeof fetch>();
    await expect(createEvalApi('', auth, raw).upload(input())).rejects.toMatchObject({
      message: 'Could not prepare the recording upload. Test reason', status, code: 'upload_error',
    });
    expect(auth.mock.calls.map(requestPath)).toEqual(['/v1/uploads/audio']);
    expect(raw).not.toHaveBeenCalled();
  });

  it('reports a signed-start network failure without transferring the recording', async () => {
    const auth = vi.fn<typeof fetch>().mockRejectedValue(new TypeError('network'));
    const raw = vi.fn<typeof fetch>();
    await expect(createEvalApi('', auth, raw).upload(input())).rejects.toThrow('Could not prepare the recording upload');
    expect(auth.mock.calls.map(requestPath)).toEqual(['/v1/uploads/audio']);
    expect(raw).not.toHaveBeenCalled();
  });

  it.each([
    [403, 'Storage upload permission expired'],
    [500, 'Could not send the recording to storage (500)'],
  ])('reports a storage HTTP %i without calling another API endpoint', async (status, message) => {
    const auth = vi.fn<typeof fetch>().mockResolvedValueOnce(new Response(JSON.stringify(target)));
    const raw = vi.fn<typeof fetch>().mockResolvedValue(new Response(null, { status }));
    await expect(createEvalApi('', auth, raw).upload(input())).rejects.toThrow(message);
    expect(auth.mock.calls.map(requestPath)).toEqual(['/v1/uploads/audio']);
  });
});


it('bounds a stalled recording PUT and reuses the signed target on retry', async () => {
  vi.useFakeTimers();
  try {
    const upload = { upload_id: 'u', upload: { url: 'https://storage.googleapis.com/b/o', method: 'PUT', headers: {} } };
    const auth = vi.fn<typeof fetch>().mockResolvedValueOnce(Response.json(upload)).mockResolvedValueOnce(Response.json({ status: 'transcribing' }));
    const storage = vi.fn<typeof fetch>().mockImplementationOnce(() => new Promise(() => {})).mockResolvedValueOnce(new Response(null));
    const api = createEvalApi('', auth, storage);
    const input = { file: new File(['audio'], 'x.mp3'), change_goal: 'g', language: 'en' };
    const failed = expect(api.upload(input)).rejects.toThrow('recording upload timed out');
    await vi.advanceTimersByTimeAsync(30_000);
    const signal = storage.mock.calls[0][1]?.signal;
    expect(signal?.aborted).toBe(false);
    expect(storage.mock.calls[0][1]?.credentials).toBe('omit');
    expect(new Headers(storage.mock.calls[0][1]?.headers).has('Authorization')).toBe(false);
    await vi.advanceTimersByTimeAsync(SIGNED_RECORDING_PUT_TIMEOUT_MS - 30_000);
    await failed;
    expect(signal?.aborted).toBe(true);
    expect(auth.mock.calls.map(requestPath)).toEqual(['/v1/uploads/audio']);
    await expect(api.upload(input)).resolves.toMatchObject({ status: 'transcribing' });
    expect(auth.mock.calls.map(requestPath)).toEqual(['/v1/uploads/audio', '/v1/uploads/u/complete']);
  } finally { vi.useRealTimers(); }
});
