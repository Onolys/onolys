/** Message of a thrown error, or the generic "could not load" text. */
export const /** Share the run-load retry wording across the history, comparison and run screens. */ errorMessage = (error: unknown) => error instanceof Error ? error.message : 'Could not load run. Please try again.';
