import { ErrorNote } from '@ds';
import type { DatasetError } from './api';

/** Top-of-page banner naming datasets the server could not load; absent when there are none. */
export function DatasetErrorBanner({ errors }: { errors: DatasetError[] }) {
  if (errors.length === 0) return null;
  return <ErrorNote>Failed to load {errors.length === 1 ? 'dataset' : 'datasets'}: {errors.map(e => e.dataset_id).join(', ')}. Other datasets are available.</ErrorNote>;
}
