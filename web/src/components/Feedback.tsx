import type { ReactNode } from 'react';
import { AlertIcon, CloudOffIcon, RotateIcon } from './Icons';

export function Spinner({ size = 16, label }: { size?: number; label?: string }) {
  return (
    <span
      className="spinner"
      style={{ width: size, height: size }}
      role={label ? 'status' : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
    />
  );
}

interface OfflinePanelProps {
  message: string;
  onRetry: () => void;
  retrying?: boolean;
  title?: string;
}

/** Friendly panel when the local backend does not respond (replaces a blank page). */
export function OfflinePanel({
  message,
  onRetry,
  retrying = false,
  title = 'Could not reach the local server',
}: OfflinePanelProps) {
  return (
    <div className="feedback-panel" role="alert">
      <div className="feedback-ic bad">
        <CloudOffIcon size={26} />
      </div>
      <h2>{title}</h2>
      <p>{message}</p>
      <p className="feedback-note">
        The FragClip API runs at <code>http://127.0.0.1:8765</code>. This site does not start the server on its own.
      </p>
      <button type="button" className="btn primary feedback-btn" onClick={onRetry} disabled={retrying}>
        <RotateIcon size={15} className={retrying ? 'spin' : undefined} />
        {retrying ? 'Trying again…' : 'Try again'}
      </button>
    </div>
  );
}

/** Thin banner shown when the backend connection drops after the initial load. */
export function ConnectionBanner({ onRetry }: { onRetry: () => void }) {
  return (
    <div className="conn-banner" role="alert">
      <AlertIcon size={15} />
      <span>
        No connection to the local server. Reconnecting automatically…
      </span>
      <button type="button" className="btn sm" onClick={onRetry}>
        <RotateIcon size={13} />
        Try now
      </button>
    </div>
  );
}

interface InlineErrorProps {
  title?: string;
  message: string;
  onRetry?: () => void;
  children?: ReactNode;
}

/** Inline error message for page/panel loading states. */
export function InlineError({ title = 'Could not load', message, onRetry, children }: InlineErrorProps) {
  return (
    <div className="feedback-panel compact" role="alert">
      <div className="feedback-ic bad">
        <AlertIcon size={22} />
      </div>
      <h2>{title}</h2>
      <p>{message}</p>
      <div className="feedback-actions">
        {onRetry ? (
          <button type="button" className="btn" onClick={onRetry}>
            <RotateIcon size={14} />
            Try again
          </button>
        ) : null}
        {children}
      </div>
    </div>
  );
}
