// @vitest-environment jsdom
import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { DatasetErrorBanner } from './DatasetErrorBanner';

describe('DatasetErrorBanner', () => {
  it('renders nothing without errors', () => {
    const { container } = render(<DatasetErrorBanner errors={[]} />);
    expect(container.innerHTML).toBe('');
  });
  it('names each failing dataset', () => {
    render(<DatasetErrorBanner errors={[{ dataset_id: 'midas-es', reason: 'ValidationError' }, { dataset_id: 'other', reason: 'x' }]} />);
    const banner = screen.getByRole('alert');
    expect(banner.textContent).toContain('midas-es');
    expect(banner.textContent).toContain('other');
  });
});
