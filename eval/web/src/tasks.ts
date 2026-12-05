import type { components } from './generated/schema';

/** The kind of a run: coding engines, or clinician detection. */
export type Task = components['schemas']['TaskOption']['id'];
export const /** Name each run kind for badges and the New run toggle. */ TASK_LABELS: Record<Task, string> = { coding: 'Coding', clinician_detection: 'Clinician detection' };
export const /** Tell whether a run kind is clinician detection, which has no engines or coding tabs. */ isDetection = (task: Task | undefined) => task === 'clinician_detection';
