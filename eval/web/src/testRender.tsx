import { render as rtlRender, type RenderOptions } from '@testing-library/react';
import { QueryClientProvider } from '@tanstack/react-query';
import { useState, type ReactElement, type ReactNode } from 'react';
import { MemoryRouter, useLocation } from 'react-router';
import { createEvalQueryClient } from './queries';

function Providers({ children, route }: { children: ReactNode; route: string }) {
  const [client] = useState(createEvalQueryClient);
  return <QueryClientProvider client={client}><MemoryRouter initialEntries={[route]}>{children}<LocationProbe /></MemoryRouter></QueryClientProvider>;
}

function LocationProbe() {
  const { pathname, search } = useLocation();
  return <i hidden data-router-location={pathname + search} />;
}

/** The router's current path and query, for asserting navigation. */
export const currentLocation = () => document.querySelector('[data-router-location]')?.getAttribute('data-router-location') ?? '';

/** Render inside the router and query providers the app mounts in Root. */
export function render(ui: ReactElement, { route = '/', ...options }: Omit<RenderOptions, 'wrapper'> & { route?: string } = {}) {
  return rtlRender(ui, { ...options, wrapper: ({ children }) => <Providers route={route}>{children}</Providers> });
}
