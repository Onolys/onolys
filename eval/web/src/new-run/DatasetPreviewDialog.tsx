import { useQuery } from '@tanstack/react-query';
import type { RefObject } from 'react';
import { Badge, Button, NOTE } from '@ds';
import { CODE_META } from '../../../../onolys/web/src/features/report/codeMeta';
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
        {transcript.turns.every(turn => turn.codes === null) && <p className={NOTE}>No human behavior codes for these turns.</p>}
        <ul className="space-y-2">
          {transcript.turns.map(turn => <li key={turn.id} className="break-words rounded-md border p-3">
            <p className="text-sm font-semibold">{turn.speaker}{turn.role && <span className={NOTE}> · {turn.role}</span>}</p>
            <p className="whitespace-pre-wrap">{turn.text}{turn.truncated && '…'}</p>
            {turn.codes?.length === 0 && <p className={NOTE}>No behavior code</p>}
            {!!turn.codes?.length && <div className="mt-2 flex flex-wrap gap-1" aria-label="Human behavior codes">
              {turn.codes.map(code => <Badge key={code} variant="secondary">{CODE_META[code]?.label ?? code}</Badge>)}
            </div>}
          </li>)}
        </ul>
      </> : <p className={NOTE}>No transcript excerpt is available.</p>}
    </section>
  </div>;
}
