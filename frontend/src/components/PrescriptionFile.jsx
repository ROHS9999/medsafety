import { useEffect, useState } from 'react';
import { ExternalLink, FileText } from 'lucide-react';
import { api } from '../api/endpoints';
import { Alert, EmptyState, Spinner } from './ui';

// The file endpoint needs the token, so an <img src> cannot load it: fetch it as a blob.
export default function PrescriptionFile({ id, hasFile }) {
  const [state, setState] = useState({ loading: !!hasFile, url: null, type: '', error: '' });

  useEffect(() => {
    if (!hasFile) return undefined;
    let url = null;
    let stop = false;
    setState({ loading: true, url: null, type: '', error: '' });
    api.prescriptions.file(id)
      .then((blob) => {
        if (stop) return;
        url = URL.createObjectURL(blob);
        setState({ loading: false, url, type: blob.type, error: '' });
      })
      .catch((e) => !stop && setState({ loading: false, url: null, type: '', error: e.message }));
    return () => { stop = true; if (url) URL.revokeObjectURL(url); };
  }, [id, hasFile]);

  if (!hasFile) return <EmptyState icon={FileText} title="No file was uploaded" text="Add the medicines by hand using “Add a missing medicine”." />;
  if (state.loading) return <div className="flex items-center justify-center gap-3 py-16 text-sm text-slate-500"><Spinner /> Loading the photo…</div>;
  if (state.error) return <Alert tone="error" title="Could not load the file">{state.error}</Alert>;

  const isImage = state.type.startsWith('image/');
  return (
    <div>
      {isImage ? (
        <img src={state.url} alt="Uploaded prescription" className="max-h-[70vh] w-full rounded-lg border border-slate-200 bg-slate-50 object-contain" />
      ) : (
        <iframe title="Uploaded prescription" src={state.url} className="h-[70vh] w-full rounded-lg border border-slate-200" />
      )}
      <a href={state.url} target="_blank" rel="noreferrer" className="mt-2 inline-flex items-center gap-1 text-sm font-medium text-teal-700 hover:underline">
        Open full size <ExternalLink className="h-3.5 w-3.5" />
      </a>
    </div>
  );
}
