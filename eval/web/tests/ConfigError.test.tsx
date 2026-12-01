// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { ConfigError } from '@/ConfigError';
import { UPLOAD_ACCEPT, MAX_GOAL_CHARS, MAX_UPLOAD_MIB } from '@/constants';

afterEach(cleanup);
describe('boot configuration error', () => {
  it('names the invalid setting in an alert', () => {
    render(<ConfigError error={new Error('VITE_EVAL_API_URL must be an HTTPS origin')} />);
    expect(screen.getByRole('alert').textContent).toContain('Configuration error');
    expect(screen.getByRole('alert').textContent).toContain('VITE_EVAL_API_URL must be an HTTPS origin');
  });
});

describe('shared limits', () => {
  it('keeps the current values', () => {
    expect(UPLOAD_ACCEPT).toBe('.mp3,.wav,.m4a,.webm,.ogg,.json,.txt');
    expect(MAX_GOAL_CHARS).toBe(4000);
    expect(MAX_UPLOAD_MIB).toBe(300);
  });
});
