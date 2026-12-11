// @vitest-environment jsdom
import { createRef } from 'react';
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import type { RunUnit } from '@/api';
import { unitLogsUrl } from '@/run/logsUrl';
import { UnitDetailsDialog } from '@/run/UnitDetailsDialog';

afterEach(cleanup);
const combo = { model: 'claude', tier: 'sonnet', effort: 'low' };
const unitMetadata = { combo, combo_key: 'claude/sonnet/low', repeat: 0, error_code: null };
const unit = (patch: Partial<RunUnit> = {}): RunUnit => ({ ...unitMetadata, unit_id: 'abc123', session_id: 's1', engine: 'miti', status: 'failed', stage: 'coding', error_code: 'invalid_parameters', ...patch });
const show = (u = unit(), onOpenChange = vi.fn(), returnFocus = createRef<HTMLElement>()) => render(<UnitDetailsDialog attempt="1 / 1" unit={u} open onOpenChange={onOpenChange} returnFocus={returnFocus} />);

it('is closed when open is false and renders no trigger button of its own', () => {
  render(<UnitDetailsDialog attempt="1 / 1" unit={unit()} open={false} onOpenChange={vi.fn()} returnFocus={createRef()} />);
  expect(screen.queryByRole('dialog')).toBeNull();
  expect(screen.queryByRole('button')).toBeNull();
});
it('known code: popup title with unit id, chips, explanation, copyable ids and logs', () => {
  show();
  const d = screen.getByRole('dialog', { name: 'Unit abc123 failed' });
  expect(within(d).getAllByText('invalid_parameters')).toHaveLength(2);
  expect(within(d).getByText('coding')).toBeTruthy();
  expect(within(d).getByText(/request could not be run with this input/)).toBeTruthy();
  expect(within(d).getByRole('button', { name: 'Copy unit id' })).toBeTruthy();
  expect(within(d).getByRole('button', { name: 'Copy session id' })).toBeTruthy();
  expect(within(d).getByRole('button', { name: 'Copy error code' })).toBeTruthy();
  expect(within(d).getByText(/Logs/)).toBeTruthy();
});
it('no longer shows the description, the "What to try" hint or the stored-code note', () => {
  show();
  const d = screen.getByRole('dialog');
  expect(d.textContent).not.toContain('This unit did not finish');
  expect(d.textContent).not.toContain('what to try next');
  expect(d.textContent).not.toContain('What to try');
  expect(d.textContent).not.toMatch(/Check the run config/);
  expect(d.textContent).not.toContain('Only the error code is stored');
  expect(d.textContent).not.toContain('never the full message');
  expect(d.querySelector('.run-error-fix')).toBeNull();
});
it('unknown code shows the code and a generic explanation', () => {
  show(unit({ error_code: 'weird_thing' }));
  const d = screen.getByRole('dialog');
  expect(within(d).getAllByText('weird_thing').length).toBeGreaterThan(0);
  expect(within(d).getByText(/not recognised/)).toBeTruthy();
  expect(d.textContent).not.toMatch(/Rerun the unit/);
});
it('copy writes the unit id', async () => {
  const writeText = vi.fn().mockResolvedValue(undefined);
  Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });
  show();
  await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Copy unit id' })); });
  expect(writeText).toHaveBeenCalledWith('abc123');
});
it('Logs link points at the unit logs; placeholder ids get a disabled hint', () => {
  show();
  const link = screen.getByRole('link', { name: /Logs/ });
  expect(link.getAttribute('href')).toBe(unitLogsUrl('abc123'));
  expect(link.getAttribute('target')).toBe('_blank');
  cleanup();
  show(unit({ unit_id: 'cell-9' }));
  expect(screen.queryByRole('link', { name: /Logs/ })).toBeNull();
  const off = screen.getByText('Logs').closest('[aria-disabled="true"]')!;
  expect(off.getAttribute('title')).toMatch(/No logs/);
});
it('Escape asks the parent to close it, and focus returns to the given element', async () => {
  const onOpenChange = vi.fn();
  const target = document.body.appendChild(document.createElement('button'));
  const { rerender } = show(unit(), onOpenChange, { current: target });
  fireEvent.keyDown(screen.getByRole('dialog'), { key: 'Escape' });
  expect(onOpenChange).toHaveBeenCalledWith(false);
  rerender(<UnitDetailsDialog attempt="1 / 1" unit={unit()} open={false} onOpenChange={onOpenChange} returnFocus={{ current: target }} />);
  await waitFor(() => expect(document.activeElement).toBe(target));
  target.remove();
});
