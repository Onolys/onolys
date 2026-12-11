import { useState } from 'react';
import { hashKey, QueryClient, queryOptions, type QueryKey } from '@tanstack/react-query';
import type { EvalApi, Mode } from './api';
import { RUN_TASKS } from './constants';

/** Shared defaults: callers opt in to retry, so a failed request surfaces once, and focus never refetches. */
export const /** Let each screen opt into polling and retries according to the operation it performs. */ createEvalQueryClient = () => new QueryClient({ defaultOptions: { queries: { retry: false, refetchOnWindowFocus: false } } });

const ids = new WeakMap<object, number>();
let nextId = 0;
/** A stable query-key part for an API object, so a different API never reads another API's cached results. */
export function apiKey(api: object): number {
  let id = ids.get(api);
  if (id === undefined) { id = ++nextId; ids.set(api, id); }
  return id;
}

export type RunDirectory = Awaited<ReturnType<EvalApi['runs']>>;

/** Use the same authenticated directory key for History and confirmed deletions. */
export function runDirectoryKey(api: EvalApi): QueryKey {
  return ['runs', apiKey(api)];
}

/** Keep a failed query's retry action visible while React Query clears its error during refetch. */
export function useQueryRetry(key: QueryKey, query: { error: Error | null; isFetching: boolean; refetch: () => Promise<unknown> }) {
  const scope = hashKey(key);
  const [attempt, setAttempt] = useState<{ scope: string; error: Error } | null>(null);
  const active = attempt?.scope === scope ? attempt : null;
  const error = active?.error ?? query.error;
  const pending = active !== null || query.isFetching;
  const retry = async () => {
    if (pending || !error) return;
    const current = { scope, error };
    setAttempt(current);
    try { await query.refetch(); }
    finally { setAttempt(previous => previous === current ? null : previous); }
  };
  return { error, pending, retry };
}

/** Share the options catalog while keeping upload-specific requests scoped to their input. */
export function evalOptionsQuery(api: EvalApi, mode: Mode, uploadId?: string) {
  return queryOptions({
    queryKey: ['options', apiKey(api), mode, uploadId],
    queryFn: async () => {
      const options = await api.options(mode, uploadId);
      const tasks = options.tasks;
      if (!Array.isArray(tasks) || tasks.length !== RUN_TASKS.length || !RUN_TASKS.every(
        id => tasks.some(task => task?.id === id && typeof task.label === 'string' && task.label.trim()),
      )) throw new Error('Run options did not include the required task catalog.');
      return options;
    },
  });
}
