import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { Checkbox, DataTable, type Column } from '@ds';

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

type Row = { id: string; name: string; size: number };
const rows: Row[] = [{ id: 'a', name: 'Alpha', size: 3 }, { id: 'b', name: 'Beta', size: 1 }];
const columns: Column<Row>[] = [
  { key: 'pick', header: '', srHeader: 'Select', width: '10%', value: () => null, sortable: false, render: row => <Checkbox aria-label={`Pick ${row.name}`} /> },
  { key: 'name', header: 'Name', width: '50%', value: row => row.name },
  { key: 'size', header: 'Size', width: '40%', value: row => row.size },
];
const widthOf = (name: string) => parseFloat(screen.getByRole('columnheader', { name }).style.width);
const tableWidth = (px: number) => vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue({ width: px } as DOMRect);

it('keeps a fixed table layout and gives every column a resize handle', () => {
  render(<DataTable resizable searchThreshold={Infinity} rows={rows} columns={columns} rowKey={row => row.id} ariaLabel="Things" />);
  expect(screen.getByRole('table', { name: 'Things' }).className).toContain('ui-resizable-table');
  expect(screen.getAllByRole('columnheader').map(header => header.textContent)).toEqual(['Select', 'Name', 'Size']);
  expect(screen.getAllByRole('separator')).toHaveLength(3);
  expect(screen.getByRole('separator', { name: 'Resize Name column' })).toBeTruthy();
  expect(screen.getByRole('columnheader', { name: 'Select' }).querySelector('.sr-only')?.textContent).toBe('Select');
});

it('widens a column from the keyboard and takes the width from its neighbour, keeping the total fixed', () => {
  render(<DataTable resizable searchThreshold={Infinity} rows={rows} columns={columns} rowKey={row => row.id} />);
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
  render(<DataTable resizable searchThreshold={Infinity} rows={rows} columns={columns} rowKey={row => row.id} />);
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

it('moves the last column’s left edge and borrows width from the column before it', () => {
  render(<DataTable resizable searchThreshold={Infinity} rows={rows} columns={columns} rowKey={row => row.id} />);
  const handle = screen.getByRole('separator', { name: 'Resize Size column' });
  fireEvent.keyDown(handle, { key: 'ArrowLeft' });
  expect([widthOf('Name'), widthOf('Size')]).toEqual([48, 42]);
  expect(handle.getAttribute('data-edge')).toBe('left');
});

it('opens the row from a click, Enter and Space but not from controls inside the row', () => {
  const onRowClick = vi.fn();
  render(<DataTable resizable searchThreshold={Infinity} rows={rows} columns={columns} rowKey={row => row.id} onRowClick={row => onRowClick(row.id)} />);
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
  render(<DataTable resizable searchThreshold={Infinity} rows={rows} columns={columns} rowKey={row => row.id} />);
  const row = screen.getByText('Alpha').closest('tr')!;
  expect(row.getAttribute('tabindex')).toBeNull();
  expect(row.className).not.toContain('cursor-pointer');
});

it('sorts from the header but not from its resize handle, and reports the sort', () => {
  const onSort = vi.fn();
  render(<DataTable resizable searchThreshold={Infinity} rows={rows} columns={columns} rowKey={row => row.id} onSort={onSort} />);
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
  const view = render(<DataTable resizable searchThreshold={Infinity} rows={rows} columns={columns} rowKey={row => row.id} footer={<span>2 things</span>} />);
  expect(screen.getByText('2 things')).toBeTruthy();
  view.rerender(<DataTable resizable searchThreshold={Infinity} rows={[]} columns={columns} rowKey={row => row.id} empty="Nothing here." footer={<span>0 things</span>} />);
  expect(screen.getByText('Nothing here.')).toBeTruthy();
});

it('makes only rows accepted by rowClickable clickable and focusable', () => {
  const onRowClick = vi.fn();
  render(<DataTable resizable searchThreshold={Infinity} rows={rows} columns={columns} rowKey={row => row.id} onRowClick={onRowClick} rowClickable={row => row.id === 'a'} />);
  const alpha = screen.getByText('Alpha').closest('tr')!, beta = screen.getByText('Beta').closest('tr')!;
  expect(alpha.getAttribute('tabindex')).toBe('0'); expect(alpha.className).toContain('cursor-pointer');
  expect(beta.getAttribute('tabindex')).toBeNull(); expect(beta.className).not.toContain('cursor-pointer');
  fireEvent.click(beta); fireEvent.keyDown(beta, { key: 'Enter' });
  expect(onRowClick).not.toHaveBeenCalled();
  fireEvent.click(alpha);
  expect(onRowClick).toHaveBeenCalledExactlyOnceWith(rows[0]);
});

it('tones rows with rowTone', () => {
  render(<DataTable resizable searchThreshold={Infinity} rows={rows} columns={columns} rowKey={row => row.id} rowTone={row => row.id === 'b' ? 'danger' : undefined} />);
  expect(screen.getByText('Beta').closest('tr')!.className).toContain('ui-row-danger');
  expect(screen.getByText('Alpha').closest('tr')!.className).not.toContain('ui-row-danger');
});

it('is a plain fixed table without handles or clickable rows unless the optional props are used', () => {
  render(<DataTable rows={rows} columns={columns} rowKey={row => row.id} searchThreshold={Infinity} />);
  expect(screen.queryAllByRole('separator')).toHaveLength(0);
  expect(screen.getByRole('table').className).not.toContain('ui-resizable-table');
  expect(screen.getByRole('columnheader', { name: 'Name' }).style.width).toBe('50%');
  expect(screen.getByText('Alpha').closest('tr')!.getAttribute('tabindex')).toBeNull();
});

it('keeps priority low columns hideable while resizable', () => {
  const low: Column<Row>[] = [{ key: 'name', header: 'Name', width: '60%', value: row => row.name }, { key: 'size', header: 'Size', width: '40%', priority: 'low', value: row => row.size }];
  render(<DataTable resizable searchThreshold={Infinity} rows={rows} columns={low} rowKey={row => row.id} />);
  expect(screen.getByRole('columnheader', { name: 'Size' }).className).toContain('ui-col-low');
  expect(screen.getByText('Alpha').closest('tr')!.querySelectorAll('td.ui-col-low')).toHaveLength(1);
});


it('takes width from the next visible neighbour at the medium breakpoint', () => {
  vi.spyOn(window, 'matchMedia').mockImplementation(query => ({
    matches: query === '(max-width: 1000px)', addEventListener: vi.fn(), removeEventListener: vi.fn(),
  }) as unknown as MediaQueryList);
  tableWidth(800);
  const responsive: Column<Row>[] = [columns[0], columns[1], { ...columns[2], priority: 'low', width: '20%' },
    { key: 'status', header: 'Status', width: '20%', value: () => 'Done' }];
  render(<DataTable resizable searchThreshold={Infinity} rows={rows} columns={responsive} rowKey={row => row.id} />);
  const handle = screen.getByRole('separator', { name: 'Resize Name column' });
  expect([widthOf('Select'), widthOf('Name'), widthOf('Status')]).toEqual([12.5, 62.5, 25]);
  expect(screen.queryByRole('separator', { name: 'Resize Size column' })).toBeNull();
  fireEvent.keyDown(handle, { key: 'ArrowRight' });
  expect([widthOf('Name'), widthOf('Status')]).toEqual([64.5, 23]);
  fireEvent.pointerDown(handle, { clientX: 500, pointerId: 1 });
  fireEvent.pointerMove(handle, { clientX: 580, pointerId: 1 });
  fireEvent.pointerUp(handle, { clientX: 580, pointerId: 1 });
  expect(widthOf('Name')).toBeCloseTo(74.5);
  expect(widthOf('Status')).toBeCloseTo(13);
  expect(widthOf('Size')).toBe(20);
});
