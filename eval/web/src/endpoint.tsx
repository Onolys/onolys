import { useState } from 'react';
import { Select } from '@ds';
import type { Endpoint } from './api';

export const DEFAULT_ENDPOINT: Endpoint = 'miti';
const PARAM = 'endpoint';

/** Selected endpoint, kept in `?endpoint=` so links survive a reload. Falls back to `miti` until the server's list is known. */
export function useEndpoint(known: Endpoint[] | undefined): [Endpoint, (next: Endpoint) => void] {
  const [chosen, setChosen] = useState<Endpoint>(() => new URLSearchParams(window.location.search).get(PARAM) || DEFAULT_ENDPOINT);
  // A value from the URL is only trusted once the server's list contains it; until then (and if it is unknown) use the default.
  const endpoint = !known?.length ? DEFAULT_ENDPOINT : known.includes(chosen) ? chosen : known.includes(DEFAULT_ENDPOINT) ? DEFAULT_ENDPOINT : known[0];
  const choose = (next: Endpoint) => {
    const url = new URL(window.location.href);
    url.searchParams.set(PARAM, next);
    window.history.replaceState(window.history.state, '', url);
    setChosen(next);
  };
  return [endpoint, choose];
}

/** Rendered only when more than one endpoint exists; with one endpoint nothing is shown. */
export function EndpointSelect({ endpoints, value, onChange, disabled }: { endpoints: Endpoint[] | undefined; value: Endpoint; onChange: (next: Endpoint) => void; disabled?: boolean }) {
  if (!endpoints || endpoints.length < 2) return null;
  return <label className="endpoint-select">Endpoint<Select value={value} disabled={disabled} onChange={event => onChange(event.target.value)}>{endpoints.map(e => <option key={e} value={e}>{e}</option>)}</Select></label>;
}
