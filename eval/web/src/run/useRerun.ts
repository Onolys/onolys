import { useRef, useState } from 'react';
import type { EvalApi, RunSummary } from '../api';
import { errorMessage } from '../ui/errorMessage';

/** Guard against repeat submissions, then open the newly created run or expose the error. */
export function useRerun(api: EvalApi, onOpen: (id: string) => void) {
  const lock = useRef(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  const rerun = async (run: RunSummary) => {
    if (lock.current) return;
    lock.current = true;
    setPending(true);
    setError('');
    try {
      const created = await api.rerun(run.run_id);
      onOpen(created.run_id);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      lock.current = false;
      setPending(false);
    }
  };
  return { rerun, pending, error };
}
