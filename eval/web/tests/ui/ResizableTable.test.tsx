// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { Checkbox } from '@ds';
import { ResizableTable, type ResizableColumn } from '@/ui/ResizableTable';

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

type Row = { id: string; name: string; size: number };
const rows: Row[] = [{ id: 'a', name: 'Alpha', size: 3 }, { id: 'b', name: 'Beta', size: 1 }];
const columns: ResizableColumn<Row>[] = [
  { key: 'pick', header: '', srHeader: 'Select', width: '10%', value: () => null, sortable: false, render: row => <Checkbox aria-label={`Pick ${row.name}`} /> },
  { key: 'name', header: 'Name', width: '50%', value: row => row.name },
  { key: 'size', header: 'Size', width: '40%', value: row => row.size },
];
const widthOf = (name: string) => parseFloat(screen.getByRole('columnheader', { name }).style.width);
const tableWidth = (px: number) => vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue({ width: px } as DOMRect);

it('keeps a fixed table layout and gives every column a resize handle', () => {
  render(<ResizableTable rows={rows} columns={columns} rowKey={row => row.id} ariaLabel="Things" />);
  expect(screen.getByRole('table', { name: 'Things' }).className).toContain('ui-resizable-table');
  expect(screen.getAllByRole('columnheader').map(header => header.textContent)).toEqual(['Select', 'Name', 'Size']);
  expect(screen.getAllByRole('separator')).toHaveLength(3);
  expect(screen.getByRole('separator', { name: 'Resize Name column' })).toBeTruthy();
  expect(screen.getByRole('columnheader', { name: 'Select' }).querySelector('.sr-only')?.textContent).toBe('Select');
});

it('widens a column from the keyboard and takes the width from its neighbour, keeping the total fixed', () => {
  render(<ResizableTable rows={rows} columns={columns} rowKey={row => row.id} />);
  expect([widthOf('Name'), widthOf('Size')]).toEqual([50, 40]);
  const handle = screen.getByRole('separator', { name: 'Resize Name column' });
  fireEvent.keyDown(handle, { key: 'ArrowRight' });
  expect([widthOf('Name'), widthOf('Size')]).toEqual([52, 38]);
  expect(Number(handle.getAttribute('aria-valuenow'))).toBe(52);
  fireEvent.keyDown(handle, { key: 'ArrowLeft' });
  fireEvent.keyDown(handle, { key: 'ArrowLeft' });
  expect(widthOf('Name')).toBe(48);
  expect(widthOf('Select') + widthOf('Name') + widthOf('Size')).toBeCloseTo(100);
});

it('resizes by dragging the header edge in pixels and never shrinks a column below the minimum', () => {
  tableWidth(1000);
  render(<ResizableTable rows={rows} columns={columns} rowKey={row => row.id} />);
  const handle = screen.getByRole('separator', { name: 'Resize Name column' });
  fireEvent.pointerDown(handle, { clientX: 500, pointerId: 1 });
  fireEvent.pointerMove(handle, { clientX: 600, pointerId: 1 });
  fireEvent.pointerUp(handle, { clientX: 600, pointerId: 1 });
  expect([widthOf('Name'), widthOf('Size')]).toEqual([60, 30]);
  fireEvent.pointerDown(handle, { clientX: 600, pointerId: 1 });
  fireEvent.pointerMove(handle, { clientX: 1500, pointerId: 1 });
  fireEvent.pointerUp(handle, { clientX: 1500, pointerId: 1 });
  expect(widthOf('Size')).toBeGreaterThanOrEqual(4);
  expect(widthOf('Select') + widthOf('Name') + widthOf('Size')).toBeCloseTo(100);
});

it('the last column resizes against the column before it', () => {
  render(<ResizableTable rows={rows} columns={columns} rowKey={row => row.id} />);
  fireEvent.keyDown(screen.getByRole('separator', { name: 'Resize Size column' }), { key: 'ArrowRight' });
  expect([widthOf('Name'), widthOf('Size')]).toEqual([48, 42]);
});

it('opens the row from a click, Enter and Space but not from controls inside the row', () => {
  const onRowClick = vi.fn();
  render(<ResizableTable rows={rows} columns={columns} rowKey={row => row.id} onRowClick={row => onRowClick(row.id)} />);
  const row = screen.getByText('Alpha').closest('tr')!;
  expect(row.getAttribute('tabindex')).toBe('0');
  expect(row.className).toContain('cursor-pointer');
  fireEvent.click(screen.getByText('Alpha'));
  expect(onRowClick).toHaveBeenLastCalledWith('a');
  fireEvent.keyDown(row, { key: 'Enter' });
  fireEvent.keyDown(row, { key: ' ' });
  expect(onRowClick).toHaveBeenCalledTimes(3);
  const checkbox = screen.getByRole('checkbox', { name: 'Pick Alpha' });
  fireEvent.click(checkbox);
  fireEvent.keyDown(checkbox, { key: ' ' });
  fireEvent.keyDown(checkbox, { key: 'Enter' });
  expect(onRowClick).toHaveBeenCalledTimes(3);
});

it('rows are plain and unfocusable without onRowClick', () => {
  render(<ResizableTable rows={rows} columns={columns} rowKey={row => row.id} />);
  const row = screen.getByText('Alpha').closest('tr')!;
  expect(row.getAttribute('tabindex')).toBeNull();
  expect(row.className).not.toContain('cursor-pointer');
});

it('sorts from the header but not from its resize handle, and reports the sort', () => {
  const onSort = vi.fn();
  render(<ResizableTable rows={rows} columns={columns} rowKey={row => row.id} onSort={onSort} />);
  const name = screen.getByRole('columnheader', { name: 'Name' });
  fireEvent.click(within(name).getByRole('separator'));
  expect(name.getAttribute('aria-sort')).toBe('none');
  expect(onSort).not.toHaveBeenCalled();
  fireEvent.click(name);
  expect(name.getAttribute('aria-sort')).toBe('ascending');
  fireEvent.keyDown(name, { key: 'Enter' });
  expect(name.getAttribute('aria-sort')).toBe('descending');
  expect(onSort).toHaveBeenCalledTimes(2);
  expect(screen.getAllByRole('row').slice(1).map(row => row.textContent)).toEqual(['Beta1', 'Alpha3']);
});

it('shows the footer and the empty message', () => {
  const view = render(<ResizableTable rows={rows} columns={columns} rowKey={row => row.id} footer={<span>2 things</span>} />);
  expect(screen.getByText('2 things')).toBeTruthy();
  view.rerender(<ResizableTable rows={[]} columns={columns} rowKey={row => row.id} empty="Nothing here." footer={<span>0 things</span>} />);
  expect(screen.getByText('Nothing here.')).toBeTruthy();
});

it('makes only rows accepted by rowClickable clickable and focusable', () => {
  const onRowClick = vi.fn();
  render(<ResizableTable rows={rows} columns={columns} rowKey={row => row.id} onRowClick={onRowClick} rowClickable={row => row.id === 'a'} />);
  const alpha = screen.getByText('Alpha').closest('tr')!, beta = screen.getByText('Beta').closest('tr')!;
  expect(alpha.getAttribute('tabindex')).toBe('0'); expect(alpha.className).toContain('cursor-pointer');
  expect(beta.getAttribute('tabindex')).toBeNull(); expect(beta.className).not.toContain('cursor-pointer');
  fireEvent.click(beta); fireEvent.keyDown(beta, { key: 'Enter' });
  expect(onRowClick).not.toHaveBeenCalled();
  fireEvent.click(alpha);
  expect(onRowClick).toHaveBeenCalledExactlyOnceWith(rows[0]);
});

it('tones rows with rowTone', () => {
  render(<ResizableTable rows={rows} columns={columns} rowKey={row => row.id} rowTone={row => row.id === 'b' ? 'danger' : undefined} />);
  expect(screen.getByText('Beta').closest('tr')!.className).toContain('ui-row-danger');
  expect(screen.getByText('Alpha').closest('tr')!.className).not.toContain('ui-row-danger');
});
