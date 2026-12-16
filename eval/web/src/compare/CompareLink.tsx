import { useCallback, type ComponentProps } from 'react';
import { Link, useLocation, useNavigate } from 'react-router';
import type { RunSummary } from '../api';
import { buildCompareUrl, compareOverview, type CompareUrlState } from './compareUrl';
export type CompareNavigate = (state: CompareUrlState, replace?: boolean) => void;
/** Programmatic navigation to an eval view: keeps unrelated query parameters and pushes (or replaces) a history entry. */
export function useEvalNavigate(): CompareNavigate {
 const navigate = useNavigate();
 const { search } = useLocation();
 return useCallback((state, replace = false) => navigate({ search: buildCompareUrl(state, search) }, { replace }), [navigate, search]);
}
/** Link to an eval screen while carrying forward unrelated query parameters. */
export function EvalLink({ state, ...props }: { state: CompareUrlState } & Omit<ComponentProps<typeof Link>, 'to'>) {
 const { search } = useLocation();
 return <Link {...props} to={{ search: buildCompareUrl(state, search) }} />;
}
/** Open the overview with a single run selected for comparison. */
export function CompareLink({ run, ...props }: { run: Pick<RunSummary,'run_id'> } & Omit<ComponentProps<typeof Link>, 'to' | 'children'>) {
 return <EvalLink state={compareOverview([run.run_id], 'run')} {...props}>Compare</EvalLink>;
}
