// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { ComboSelector } from '@/compare/ComboSelector';
afterEach(cleanup);
const options = ['a', 'b', 'c', 'd', 'e'].map(key => ({ key, label: `model-${key}` }));
const chip = (key: string) => screen.getByRole('checkbox', { name: new RegExp(`model-${key}`) });

it('describes Human without listing a choice and prevents deselecting the final run', () => {
 const onChange = vi.fn();
 render(<ComboSelector options={options} selected={['a']} onChange={onChange} />);
 expect(screen.queryByRole('checkbox', { name: 'Human' })).toBeNull();
 expect(screen.getByText('Human is always shown. Pick up to 4 runs to compare.')).toBeTruthy();
 expect(chip('a').getAttribute('aria-checked')).toBe('true');
 expect(chip('a')).toHaveProperty('disabled', true);
 fireEvent.click(chip('a'));
 expect(onChange).not.toHaveBeenCalled();
 fireEvent.click(chip('b'));
 expect(onChange).toHaveBeenCalledWith(['a', 'b']);
});

it('blocks a fifth run while allowing a selected run to be removed', () => {
 const onChange = vi.fn();
 render(<ComboSelector options={options} selected={['a', 'b', 'c', 'd']} onChange={onChange} />);
 expect(screen.getByRole('group', { name: 'Runs to compare' })).toBeTruthy();
 expect(chip('e')).toHaveProperty('disabled', true);
 fireEvent.click(chip('e'));
 expect(onChange).not.toHaveBeenCalled();
 fireEvent.click(chip('a'));
 expect(onChange).toHaveBeenCalledWith(['b', 'c', 'd']);
});

it('shows the failure on a selected run while allowing it to be removed', () => {
 const onChange = vi.fn();
 const choices = options.map(option => option.key === 'b' ? { ...option, failure: 'invalid_parameters' } : option);
 render(<ComboSelector options={choices} selected={['a', 'b']} onChange={onChange} />);
 expect(screen.getByText('failed: invalid_parameters')).toBeTruthy();
 expect(chip('b').getAttribute('aria-checked')).toBe('true');
 fireEvent.click(chip('b'));
 expect(onChange).toHaveBeenCalledWith(['a']);
});
