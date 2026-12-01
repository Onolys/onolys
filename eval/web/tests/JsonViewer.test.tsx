// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { afterEach, expect, it, vi } from 'vitest';
import { JsonDialog, prettyJson } from '@/JsonViewer';

afterEach(cleanup);
const value = { alpha: 1, nested: { list: [1, 2, 3] } };

it('Copy writes the pretty JSON and clears feedback when the dialog reopens', async () => {
  const writeText = vi.fn().mockResolvedValue(undefined);
  const onOpenChange = vi.fn();
  Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText } });
  const { rerender } = render(<JsonDialog open onOpenChange={onOpenChange} title="Payload" value={value} />);
  fireEvent.click(await screen.findByRole('button', { name: 'Copy' }));
  expect(await screen.findByText('Copied.')).toBeTruthy();
  expect(writeText).toHaveBeenCalledWith(prettyJson(value));
  rerender(<JsonDialog open={false} onOpenChange={onOpenChange} title="Payload" value={value} />);
  expect(screen.queryByRole('dialog')).toBeNull();
  rerender(<JsonDialog open onOpenChange={onOpenChange} title="Payload" value={value} />);
  expect((await screen.findByRole('status')).textContent).toBe('');
});
it('reports a failed copy', async () => {
  Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText: vi.fn().mockRejectedValue(new Error('no')) } });
  render(<JsonDialog open onOpenChange={vi.fn()} title="Payload" value={value} />);
  fireEvent.click(await screen.findByRole('button', { name: 'Copy' }));
  expect(await screen.findByText(/Could not copy/)).toBeTruthy();
});
it('shows loading and error states without JSON, with Retry', () => {
  const retry = vi.fn();
  const { rerender } = render(<JsonDialog open onOpenChange={vi.fn()} title="T" loading />);
  expect(screen.getByText('Loading JSON…')).toBeTruthy();
  expect(screen.queryByTestId('json-scroll')).toBeNull();
  rerender(<JsonDialog open onOpenChange={vi.fn()} title="T" error="Boom" onRetry={retry} />);
  fireEvent.click(screen.getByRole('button', { name: 'Retry JSON' }));
  expect(retry).toHaveBeenCalled();
  expect(screen.queryByTestId('json-scroll')).toBeNull();
});
it('shows the JSON in a keyboard-focusable monospace block that wraps and scrolls vertically only', async () => {
  render(<JsonDialog open onOpenChange={vi.fn()} title="Payload" value={value} />);
  const scroll = (await screen.findByTestId('json-scroll')) as HTMLElement;
  expect(scroll.tabIndex).toBe(0);
  expect(scroll.querySelector('pre')).toBeTruthy();
  const css = readFileSync(resolve(import.meta.dirname, '../src/ui/ui.css'), 'utf8');
  const rule = css.match(/\.ui-json \{[^}]*\}/)![0];
  expect(rule).toMatch(/max-height: \d+dvh/);
  expect(rule).toMatch(/overflow-y: auto/);
  expect(rule).toMatch(/overflow-x: hidden/);
  expect(rule).toMatch(/white-space: pre-wrap;/);
  expect(css).toMatch(/\.ui-json pre \{[^}]*monospace/);
});
it('Esc and the close button ask to close the dialog', async () => {
  const onOpenChange = vi.fn();
  render(<JsonDialog open onOpenChange={onOpenChange} title="Payload" value={value} />);
  const dialog = await screen.findByRole('dialog', { name: 'Payload' });
  fireEvent.keyDown(dialog, { key: 'Escape' });
  expect(onOpenChange).toHaveBeenCalledWith(false);
  onOpenChange.mockClear();
  fireEvent.click(screen.getByRole('button', { name: 'Close' }));
  expect(onOpenChange).toHaveBeenCalledWith(false);
});
