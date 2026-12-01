// @vitest-environment jsdom
// One React: hook-using components from the shared folder (onolys/web/src/design-system) must run under eval's own React.
// A second copy resolves from onolys/web/node_modules when `resolve.dedupe` misses a package ("Invalid hook call" / null dispatcher).
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it } from 'vitest';
import { signedOutService } from 'tests/helpers/testAuth';
import { Root } from '@/Root';

afterEach(() => { cleanup(); window.history.replaceState({}, '', '/'); });

it('renders shared hook components (AuthProvider, Login, ThemeToggle) under eval Root', async () => {
  render(<Root service={signedOutService()} />);
  expect(await screen.findByRole('button', { name: 'Log in' })).toBeTruthy();
  const toggle = screen.getByRole('button', { name: /^Theme: / });
  const before = toggle.getAttribute('aria-label');
  fireEvent.click(toggle);
  expect(screen.getByRole('button', { name: /^Theme: / }).getAttribute('aria-label')).not.toBe(before);
});
