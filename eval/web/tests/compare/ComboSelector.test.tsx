// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { ComboSelector } from '@/compare/ComboSelector';
import { reportFixture } from 'tests/helpers/testReports';

afterEach(cleanup);
const choices = reportFixture('overview').meta.combos.map((combo, index) => ({
 legend: { combo, index, label: combo.label, letter: ['A', 'B'][index] },
}));
const chip = (index: number) => screen.getByRole('checkbox', { name: choices[index].legend.label });

it('describes Human without listing a choice and prevents deselecting the final run', () => {
 const onRemove = vi.fn();
 render(<ComboSelector choices={choices.slice(0, 1)} onRemove={onRemove} />);
 expect(screen.queryByRole('checkbox', { name: 'Human' })).toBeNull();
 expect(screen.getByText('Human is always shown.')).toBeTruthy();
 expect(chip(0).getAttribute('aria-checked')).toBe('true');
 expect(chip(0)).toHaveProperty('disabled', true);
 fireEvent.click(chip(0));
 expect(onRemove).not.toHaveBeenCalled();
});

it('shows the failure on a selected run and lets the user remove it by clicking its label', () => {
 const onRemove = vi.fn();
 const combo_key = choices[1].legend.combo.combo_key;
 render(<ComboSelector choices={[choices[0], { ...choices[1], failure: 'invalid_parameters' }]} onRemove={onRemove} />);
 expect(screen.getByText('failed: invalid_parameters')).toBeTruthy();
 expect(chip(1).getAttribute('aria-checked')).toBe('true');
 fireEvent.click(screen.getByText(choices[1].legend.label));
 expect(onRemove).toHaveBeenCalledExactlyOnceWith(combo_key);
 expect(document.activeElement).toBe(screen.getByRole('group', { name: 'Runs to compare' }));
});
