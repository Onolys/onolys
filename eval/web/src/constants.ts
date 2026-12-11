import { MAX_UPLOAD_BYTES } from './generated/metadata';
import type { Task } from './tasks';
export {
  ACTIVE_RUN_STATES, TERMINAL_RUN_STATES, MAX_UNITS, MAX_COMPARE_COMBOS,
  LINE_NONE, LINE_MULTI, LINE_TABLE_EVALUATION, NO_LINE_OUTPUT, GLOBAL_RATING_IDS,
} from './generated/metadata';
import { ACTIVE_RUN_STATES } from './generated/metadata';

/** Report listing `evaluation` of clinician-detection runs: one tab, no coding views. */
export const DETECTION_EVALUATION = 'detection';

export const CODING_TASK = 'coding' satisfies Task;
export const DETECTION_TASK = 'clinician_detection' satisfies Task;
export const RUN_TASKS = [CODING_TASK, DETECTION_TASK] as const;

export const /** Check the backend's active states to decide whether the run can still make progress. */ isActiveStatus = (status: string) => ACTIVE_RUN_STATES.some(value => value === status);

/** Id of the human reference column. */
export const HUMAN = 'human';

/** Status polling: first interval and the backoff ceiling. */
export const POLL_MS = 3000;
export const MAX_POLL_MS = 30000;
/** Upload form field limits (RunRequest.change_goal, name, description). */
export const MAX_GOAL_CHARS = 4000;
export const MAX_NAME_CHARS = 200;
export const MAX_DESCRIPTION_CHARS = 4000;
/** Dataset selected on New run when it is in the catalog (CASAA MITI 4 coding-training practice sessions). */
export const DEFAULT_DATASET_ID = 'casaa-miti-practice';
/** Sessions pre-selected when a dataset is chosen. */
export const DEFAULT_SESSIONS = 50;
/** Accepted upload extensions; the audio list must match the server's recording types. */
export const AUDIO_EXTENSIONS = ['mp3', 'wav', 'm4a', 'webm', 'ogg'] as const;
export const AUDIO_NAME_PATTERN = new RegExp(`\\.(${AUDIO_EXTENSIONS.join('|')})$`, 'i');
export const UPLOAD_ACCEPT = [...AUDIO_EXTENSIONS, 'json', 'txt'].map(ext => `.${ext}`).join(',');
export const MAX_UPLOAD_MIB = MAX_UPLOAD_BYTES / 1024 ** 2;
/** Number of MITI count codes in a full label set. */
export const MITI_COUNT_CODES = 10;
/** Agreement tolerance shown in the heatmap legend (mirrors core metrics/agreement.py). */
export const COUNT_TOLERANCE = 0.6;
export const GLOBAL_TOLERANCE = 0.4;
/** Reasoning snippets requested per page. */
export const SNIPPET_PAGE_SIZE = 50;
