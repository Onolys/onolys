import { QueryClient, queryOptions } from '@tanstack/react-query';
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
