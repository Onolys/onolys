// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { ComboSelector } from '@/compare/ComboSelector';
import { reportFixture } from 'tests/helpers/testReports';

afterEach(cleanup);
const choices = reportFixture('overview').meta.combos.map((combo, index) => {
 const letter = ['A', 'B'][index];
 return { key: combo.combo_key, letter, index, legend: { combo, index, label: combo.label, letter } };
});
const keys = choices.map(choice => choice.legend.combo.combo_key);
const chip = (index: number) => screen.getByRole('checkbox', { name: new RegExp(`^${choices[index].legend.letter} · `) });

it('keeps the final selected run checked and allows rechecking a visible alternative', () => {
 const onToggle = vi.fn();
 render(<ComboSelector choices={choices} selected={[keys[0]]} onToggle={onToggle} />);
 expect(screen.queryByRole('checkbox', { name: 'Human' })).toBeNull();
 expect(screen.getByText('Human is always shown.')).toBeTruthy();
 expect(chip(0).getAttribute('aria-checked')).toBe('true');
 expect(chip(0)).toHaveProperty('disabled', true);
 expect(chip(1).getAttribute('aria-checked')).toBe('false');
 fireEvent.click(chip(0));
 expect(onToggle).not.toHaveBeenCalled();
 fireEvent.click(chip(1));
 expect(onToggle).toHaveBeenCalledExactlyOnceWith(keys[1]);
});

it('shows the engine, config and version with the run failure', () => {
 const onToggle = vi.fn();
 render(<ComboSelector choices={[choices[0], { ...choices[1], failure: 'invalid_parameters' }]} selected={keys} onToggle={onToggle} />);
 expect(screen.getByText('failed: invalid_parameters')).toBeTruthy();
 const { engine, engine_version: version } = choices[1].legend.combo;
 expect(chip(1).getAttribute('aria-label')).toContain(`${engine} · `);
 expect(chip(1).getAttribute('aria-label')).toContain(`(engine-v${version})`);
 fireEvent.click(chip(1).closest('label')!.querySelector('span:last-of-type')!);
 expect(onToggle).toHaveBeenCalledExactlyOnceWith(keys[1]);
});
