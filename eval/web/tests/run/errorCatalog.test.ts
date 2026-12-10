import { describe, expect, it } from 'vitest';
import { describeError, ERROR_CATALOG } from '@/run/errorCatalog';

const REQUIRED = ['invalid_parameters', 'provider_unavailable', 'provider_error', 'rate_limited', 'timeout', 'internal_error', 'configuration_error', 'attempts_exhausted', 'scheduler_error', 'run_failed',
  'upstream_unavailable', 'deadline_exceeded', 'output_invalid', 'invalid_coded_span', 'session_too_long', 'transcription_failed', 'no_speech', 'speakers_not_separated',
  'enqueue_failed', 'cancelled', 'gold_unavailable', 'unknown'];

describe('errorCatalog', () => {
  it.each(REQUIRED)('has a complete entry for %s', code => {
    const e = describeError(code);
    expect(e.code).toBe(code);
    expect(e.title.length).toBeGreaterThan(2);
    expect(e.explanation.length).toBeGreaterThan(10);
    expect(e.fix.length).toBeGreaterThan(10);
  });
  it('lists every known code and no entry is empty', () => {
    expect(Object.keys(ERROR_CATALOG)).toEqual(expect.arrayContaining(REQUIRED));
    for (const code of Object.keys(ERROR_CATALOG)) for (const k of ['title', 'explanation', 'fix'] as const) expect(ERROR_CATALOG[code][k].trim()).not.toBe('');
  });
  it('gives the registry message and recovery guidance for invalid parameters', () => {
    const e = describeError('invalid_parameters');
    expect(e.explanation).toMatch(/could not be run/);
    expect(e.fix).toMatch(/run config/);
  });
  it('unknown code keeps the code verbatim with a generic hint', () => {
    const e = describeError('weird_new_code');
    expect(e).toMatchObject({ code: 'weird_new_code', title: 'weird_new_code' });
    expect(e.explanation).toMatch(/not recognised|unrecognised|not recognized/i);
    expect(e.fix.length).toBeGreaterThan(10);
  });
  it.each([undefined, null, '', '   '])('empty code %j gives a generic no-code entry', code => {
    const e = describeError(code);
    expect(e.code).toBe('');
    expect(e.title).toBe('Unknown error');
    expect(e.fix.length).toBeGreaterThan(10);
  });
  it('does not match Object.prototype keys', () => {
    expect(describeError('constructor').explanation).toMatch(/not recognised/);
    expect(describeError('toString').explanation).toMatch(/not recognised/);
  });
});
