/** Message of a thrown error, or the generic "could not load" text. */
export const errorMessage = (error: unknown) => error instanceof Error ? error.message : 'Could not load run. Please try again.';
