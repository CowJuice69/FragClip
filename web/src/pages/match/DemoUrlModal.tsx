import { useRef, useState, type FormEvent } from 'react';
import { Spinner } from '../../components/Feedback';
import { CloseIcon, DownloadIcon, InfoIcon, UploadIcon } from '../../components/Icons';
import { Modal } from '../../components/Modal';

interface DemoUrlModalProps {
  matchName: string;
  /** Message from the backend (e.g. 422 needs_url or 409 expired). */
  message: string | null;
  submitting: boolean;
  uploading: boolean;
  onClose: () => void;
  onSubmitUrl: (url: string) => Promise<boolean>;
  onUploadFile: (file: File) => Promise<boolean>;
}

const ALLOWED_SUFFIXES = ['.dem', '.dem.gz', '.dem.bz2', '.dem.zst', '.gz', '.bz2', '.zst'];

export function DemoUrlModal({
  matchName,
  message,
  submitting,
  uploading,
  onClose,
  onSubmitUrl,
  onUploadFile,
}: DemoUrlModalProps) {
  const [url, setUrl] = useState('');
  const [error, setError] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const value = url.trim();
    if (!value) {
      setError('Paste the direct URL of the demo file.');
      return;
    }
    let parsed: URL;
    try {
      parsed = new URL(value);
    } catch {
      setError('Enter a valid URL starting with http:// or https://.');
      return;
    }
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
      setError('The URL must start with http:// or https://.');
      return;
    }
    setError(null);
    await onSubmitUrl(value);
  };

  const handleFile = async (file: File | null) => {
    if (!file) return;
    const lower = file.name.toLowerCase();
    if (!ALLOWED_SUFFIXES.some((suffix) => lower.endsWith(suffix))) {
      setError('Unsupported file. Use .dem, .dem.gz, .dem.bz2 or .dem.zst.');
      return;
    }
    setError(null);
    await onUploadFile(file);
  };

  return (
    <Modal title="Download demo by URL" onClose={onClose} size="sm" labelledBy="demo-url-title">
      <div className="modal-head">
        <h3 id="demo-url-title">Download demo by URL</h3>
        <button type="button" className="icon-btn" onClick={onClose} aria-label="Close">
          <CloseIcon size={16} />
        </button>
      </div>

      <form className="modal-body" onSubmit={(event) => void handleSubmit(event)} noValidate>
        {message ? (
          <div className="modal-note" role="status">
            <InfoIcon size={15} />
            <span>{message}</span>
          </div>
        ) : null}
        <p className="modal-text">
          {message
            ? 'To continue, paste the direct demo file URL for '
            : 'Paste the direct demo file URL for '}
          <b>{matchName}</b> (Valve link or another server).
        </p>
        <label className="field">
          <span className="field-label">.dem file URL</span>
          <input
            className="input"
            type="url"
            inputMode="url"
            placeholder="https://…/match.dem.bz2"
            value={url}
            onChange={(event) => {
              setUrl(event.target.value);
              if (error) setError(null);
            }}
            data-autofocus
            spellCheck={false}
            autoComplete="off"
          />
        </label>
        {error ? (
          <p className="error-text" role="alert">
            {error}
          </p>
        ) : (
          <p className="hint">
            Accepts <code>.dem</code>, <code>.dem.gz</code>, <code>.dem.bz2</code> or <code>.dem.zst</code> files.
          </p>
        )}
        <div className="modal-actions">
          <button type="button" className="btn ghost" onClick={onClose} disabled={submitting}>
            Cancel
          </button>
          <button type="submit" className="btn primary" disabled={submitting || uploading}>
            {submitting ? <Spinner size={14} /> : <DownloadIcon size={15} />}
            {submitting ? 'Downloading…' : 'Download demo'}
          </button>
        </div>
      </form>

      <div className="modal-divider">
        <span>or upload the file</span>
      </div>

      <div className="modal-body modal-upload">
        <p className="modal-text">
          Have the demo on your PC? Upload the <code>.dem</code> file (up to ~500 MB). The upload creates a new match in
          the list, with automatic analysis.
        </p>
        <button
          type="button"
          className="btn"
          onClick={() => fileRef.current?.click()}
          disabled={uploading || submitting}
        >
          {uploading ? <Spinner size={14} /> : <UploadIcon size={15} />}
          {uploading ? 'Uploading…' : 'Upload .dem file'}
        </button>
        <input
          ref={fileRef}
          type="file"
          accept=".dem,.gz,.bz2,.zst"
          hidden
          onChange={(event) => {
            const file = event.target.files?.[0] ?? null;
            event.target.value = '';
            void handleFile(file);
          }}
        />
      </div>
    </Modal>
  );
}
