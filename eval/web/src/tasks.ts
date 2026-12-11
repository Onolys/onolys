import { DETECTION_TASK } from './constants';
import type { components } from './generated/schema';

/** The kind of a run: coding engines, or clinician detection. */
export type Task = components['schemas']['TaskOption']['id'];

export const /** Tell whether a run kind is clinician detection, which has no engines or coding tabs. */ isDetection = (task: Task): task is typeof DETECTION_TASK => task === DETECTION_TASK;
