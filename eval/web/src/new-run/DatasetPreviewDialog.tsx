import { useQuery } from '@tanstack/react-query';
import { useState, type RefObject } from 'react';
import { Button, LINK, NOTE } from '@ds';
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
    description="Preview the dataset transcript and any available recording." returnFocus={returnFocus} wide>
    {open && <DatasetPreviewContent api={api} dataset={dataset} />}
  </AppDialog>;
}

/** Fetch a fresh sample and player URL when the dialog is opened. */
function DatasetPreviewContent({ api, dataset }: { api: EvalApi; dataset: DatasetMetadata }) {
  const [failedUrl, setFailedUrl] = useState<string>();
  const preview = useQuery({
    queryKey: ['dataset-preview', apiKey(api), dataset.dataset_id],
    queryFn: ({ signal }) => api.datasetPreview(dataset.dataset_id, signal),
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
  const originalHasRecording = dataset.source_media?.some(media => media === 'audio' || media === 'video');
  return <div className="space-y-5">
    <section className="space-y-2">
      <h3 className="font-semibold">Published recording</h3>
      {recording ? <>
        <p className={NOTE}>{recording.title}</p>
        {/* Published recordings may lack timed captions. The dataset transcript sample is shown below. */}
        {/* eslint-disable-next-line jsx-a11y/media-has-caption */}
        <audio className="w-full" src={recording.url} controls preload="none" aria-label={recording.title} onError={() => setFailedUrl(recording.url)} />
        {recording.url === failedUrl && <p className={NOTE} role="alert">The recording could not be played. Reopen the preview to try again.</p>}
      </> : <>
        <p className={NOTE}>{transcript?.turns.length ? 'Transcript-only preview. No recording is stored in Eval.' : 'No recording is stored in Eval.'}</p>
        {originalHasRecording && dataset.source_page && <a className={LINK} href={dataset.source_page} target="_blank" rel="noreferrer">Visit original dataset source</a>}
      </>}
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
