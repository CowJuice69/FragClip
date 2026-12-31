import { Spinner } from '../../components/Feedback';
import { DownloadIcon, FolderIcon, RotateIcon } from '../../components/Icons';
import type { DemoInfo, MatchDetail } from '../../types';
import { formatBytes, formatDateTime, formatInt } from '../../utils/format';

interface FilesTabProps {
  demo: DemoInfo | null;
  status: MatchDetail['status'];
  edlHref: string;
  onAnalyze: () => void;
  analyzing: boolean;
}

export function FilesTab({ demo, status, edlHref, onAnalyze, analyzing }: FilesTabProps) {
  return (
    <div className="files-wrap">
      <section className="files-card" aria-label="Match files">
        <header className="files-head">
          <span className="files-ic">
            <FolderIcon size={17} />
          </span>
          <div>
            <div className="files-title">Demo</div>
            <div className="files-sub">Local file used for analysis and clip recording</div>
          </div>
        </header>

        {demo ? (
          <dl className="kv">
            <div className="kv-row">
              <dt>File</dt>
              <dd className="mono" title={demo.path ?? undefined}>
                {demo.path ?? '—'}
              </dd>
            </div>
            <div className="kv-row">
              <dt>Size</dt>
              <dd>{formatBytes(demo.size_bytes)}</dd>
            </div>
            <div className="kv-row">
              <dt>Tickrate</dt>
              <dd>{demo.tickrate !== null && demo.tickrate !== undefined ? `${formatInt(demo.tickrate)} tick` : '—'}</dd>
            </div>
            <div className="kv-row">
              <dt>Downloaded</dt>
              <dd>{formatDateTime(demo.downloaded_at)}</dd>
            </div>
            <div className="kv-row">
              <dt>Status</dt>
              <dd>{status === 'rendered' ? 'Rendered' : 'Available on the server'}</dd>
            </div>
          </dl>
        ) : (
          <p className="muted">No demo stored for this match.</p>
        )}

        <div className="files-actions">
          <a className="btn" href={edlHref} download title="Download the EDL (JSON) of the selected moments">
            <DownloadIcon size={15} />
            Export EDL
          </a>
          <button
            type="button"
            className="btn"
            onClick={onAnalyze}
            disabled={analyzing}
            title="Run the analysis again on this demo"
          >
            {analyzing ? <Spinner size={14} /> : <RotateIcon size={14} />}
            {analyzing ? 'Starting…' : 'Re-analyze'}
          </button>
        </div>
        <p className="hint">
          The EDL (edit decision list) exports the moments selected in the Highlights tab as a JSON document,
          ready to use in external editors. Re-analyzing replaces the current detected moments.
        </p>
      </section>
    </div>
  );
}
