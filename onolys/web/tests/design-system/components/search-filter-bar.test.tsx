// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { useState } from 'react';
import { afterEach, expect, it, vi } from 'vitest';
import { SearchFilterBar, type FilterSpec } from '@ds';

afterEach(cleanup);

/** Hold the applied query and the selections the way a page would. */
function Harness({ onSearch = vi.fn() }: { onSearch?: (query: string) => void }) {
  const [query, setQuery] = useState('');
  const [model, setModel] = useState<string[]>([]);
  const filters: FilterSpec[] = [
    { key: 'engine', label: 'Engine', options: ['MITI 4.2.1'], selected: [], onChange: () => {} },
    { key: 'model', label: 'Model', options: ['claude', 'gemini'], selected: model, onChange: setModel, formatOption: key => key === 'claude' ? 'Claude' : 'Gemini' },
  ];
  return <>
    <SearchFilterBar label="Search history" placeholder="Search runs" query={query} onSearch={next => { setQuery(next); onSearch(next); }} filters={filters} />
    <output aria-label="applied">{query}|{model.join(',')}</output>
  </>;
}

it('shows only an accessible search box, a search button and a filter button, with no heading text', () => {
  render(<Harness />);
  const input = screen.getByRole('searchbox', { name: 'Search history' });
  expect(screen.queryByText('Search history')).toBeNull();
  const search = screen.getByRole('button', { name: 'Search' });
  const filter = screen.getByRole('button', { name: 'Filters' });
  expect(input.compareDocumentPosition(search) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(search.compareDocumentPosition(filter) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(filter.getAttribute('aria-expanded')).toBe('false');
});

it('searches only on Enter or the search button, not while typing', () => {
  const onSearch = vi.fn();
  render(<Harness onSearch={onSearch} />);
  const input = screen.getByRole('searchbox');
  fireEvent.change(input, { target: { value: 'claude' } });
  expect(onSearch).not.toHaveBeenCalled();
  fireEvent.keyDown(input, { key: 'Enter' });
  expect(onSearch).toHaveBeenLastCalledWith('claude');
  fireEvent.change(input, { target: { value: 'gemini' } });
  fireEvent.click(screen.getByRole('button', { name: 'Search' }));
  expect(onSearch).toHaveBeenLastCalledWith('gemini');
  expect(screen.getByLabelText('applied').textContent).toBe('gemini|');
});

it('keeps the filter row closed until the filter button is toggled', () => {
  render(<Harness />);
  expect(screen.queryByRole('group', { name: 'Filters' })).toBeNull();
  const toggle = screen.getByRole('button', { name: 'Filters' });
  fireEvent.click(toggle);
  const group = screen.getByRole('group', { name: 'Filters' });
  expect(toggle.getAttribute('aria-expanded')).toBe('true');
  expect(within(group).getAllByRole('button').map(button => button.textContent)).toEqual(['Engine', 'Model']);
  fireEvent.click(toggle);
  expect(screen.queryByRole('group', { name: 'Filters' })).toBeNull();
});

it('multi-selects options from a compact dropdown and shows the count', () => {
  render(<Harness />);
  fireEvent.click(screen.getByRole('button', { name: 'Filters' }));
  const trigger = screen.getByRole('button', { name: 'Model' });
  fireEvent.keyDown(trigger, { key: 'Enter' });
  fireEvent.click(screen.getByRole('menuitemcheckbox', { name: 'Claude' }));
  expect(screen.getByLabelText('applied').textContent).toBe('|claude');
  fireEvent.click(screen.getByRole('menuitemcheckbox', { name: 'Gemini' }));
  expect(screen.getByLabelText('applied').textContent).toBe('|claude,gemini');
  expect(screen.getByRole('menuitemcheckbox', { name: 'Claude' }).getAttribute('aria-checked')).toBe('true');
  fireEvent.click(screen.getByRole('menuitemcheckbox', { name: 'Claude' }));
  expect(screen.getByLabelText('applied').textContent).toBe('|gemini');
  expect(screen.getByRole('button', { name: /^Model/ }).textContent).toBe('Model 1');
});

it('applies an emptied search box immediately, without Enter', () => {
  const onSearch = vi.fn();
  render(<Harness onSearch={onSearch} />);
  const input = screen.getByRole('searchbox');
  fireEvent.change(input, { target: { value: 'claude' } });
  fireEvent.keyDown(input, { key: 'Enter' });
  expect(screen.getByLabelText('applied').textContent).toBe('claude|');
  fireEvent.change(input, { target: { value: '' } });
  expect(onSearch).toHaveBeenLastCalledWith('');
  expect(screen.getByLabelText('applied').textContent).toBe('|');
});
