export {
  ACTIVE_RUN_STATES, TERMINAL_RUN_STATES, MAX_UNITS, MAX_COMPARE_COMBOS,
  LINE_NONE, LINE_MULTI, LINE_TABLE_EVALUATION, NO_LINE_OUTPUT, GLOBAL_RATING_IDS,
} from './generated/metadata';
import { ACTIVE_RUN_STATES } from './generated/metadata';

/** Comparable runs must also have a completed unit. */
export const COMPARABLE_RUN_STATES: readonly string[] = ['done', 'partial', 'cancelled'];
export const isActiveStatus = (status: string) => ACTIVE_RUN_STATES.some(value => value === status);

/** Id of the human reference column. */
export const HUMAN = 'human';
