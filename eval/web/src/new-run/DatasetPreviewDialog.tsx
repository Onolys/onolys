import { useQuery } from '@tanstack/react-query';
import type { RefObject } from 'react';
import { Button, NOTE } from '@ds';
import type { DatasetMetadata, EvalApi } from '../api';
import { apiKey } from '../queries';
import { AppDialog } from '../ui/AppDialog';

/** Show real reference assets only while the preview is open. */
export function DatasetPreviewDialog({ api, dataset, open, onOpenChange, returnFocus }: {
  api: EvalApi;
  dataset: DatasetMetadata;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  returnFocus: RefObject<HTMLButtonElement | null>;
}) {
  return <AppDialog open={open} onOpenChange={onOpenChange} title={dataset.title}
    description="Sample recording and transcript from this dataset." returnFocus={returnFocus} wide>
    {open && <DatasetPreviewContent api={api} datasetId={dataset.dataset_id} />}
  </AppDialog>;
}

/** Fetch a fresh sample and player URL when the dialog is opened. */
function DatasetPreviewContent({ api, datasetId }: { api: EvalApi; datasetId: string }) {
  const preview = useQuery({
    queryKey: ['dataset-preview', apiKey(api), datasetId],
    queryFn: ({ signal }) => api.datasetPreview(datasetId, signal),
    retry: false,
    gcTime: 0,
    refetchOnWindowFocus: false,
  });
  if (preview.isPending) return <p role="status">Loading preview…</p>;
  if (preview.isError) return <>
    <p role="alert">{preview.error.message}</p>
    <Button size="sm" type="button" variant="outline" pending={preview.isFetching} onClick={() => void preview.refetch()}>Retry preview</Button>
  </>;

  const { recording, transcript } = preview.data;
  return <div className="space-y-5">
    <section className="space-y-2">
      <h3 className="font-semibold">Recording</h3>
      {recording ? <>
        <p className={NOTE}>{recording.title}</p>
        {/* Published recordings may lack timed captions. The dataset transcript sample is shown below. */}
        {/* eslint-disable-next-line jsx-a11y/media-has-caption */}
        <audio className="w-full" src={recording.url} controls preload="none" aria-label={recording.title} />
      </> : <p className={NOTE}>No recording is published.</p>}
    </section>
    <section className="space-y-2">
      <h3 className="font-semibold">Transcript excerpt</h3>
      {transcript?.turns.length ? <>
        <p className={NOTE}>{transcript.title}</p>
        <ol className="m-0 list-none space-y-1 p-0">
          {transcript.turns.map(turn => <li key={turn.id} className="whitespace-pre-wrap wrap-anywhere">
            <strong>{turn.role === 'clinician' ? 'P' : turn.role === 'client' ? 'C' : turn.speaker}:</strong>{' '}{turn.text}{turn.truncated && '…'}
          </li>)}
        </ol>
      </> : <p className={NOTE}>No transcript excerpt is available.</p>}
    </section>
  </div>;
}
