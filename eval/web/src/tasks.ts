import type { components } from './generated/schema';

/** The kind of a run: coding engines, or clinician detection. */
export type Task = components['schemas']['TaskOption']['id'];
export const /** Tell whether a run kind is clinician detection, which has no engines or coding tabs. */ isDetection = (task: Task | undefined): task is 'clinician_detection' => task === 'clinician_detection';
