import { useEffect, useRef, useState } from 'react';
import { useUpdate } from '../context/UpdateContext';
import { AlertIcon, CloseIcon, DownloadIcon, ExternalIcon, RotateIcon, SparkIcon } from './Icons';
import { Spinner } from './Feedback';

/** After "restarting", how often to probe /api/health and when to give up. */
const WATCH_INTERVAL_MS = 800;
const WATCH_GIVE_UP_MS = 95_000;
/** How many healthy answers from the OLD version (after the server went down) mean "rolled back". */
const OLD_VERSION_HEALTHY_TRIES = 4;

function ReleaseNotesLink({ href }: { href: string | null }) {
  if (!href) return null;
  return (
    <a className="update-link" href={href} target="_blank" rel="noreferrer">
      Release notes
      <ExternalIcon size={12} />
    </a>
  );
}

/**
 * Discreet update banner under the header: "FragClip X is available" with release notes,
 * "Download and install" and "Later"; then download progress with Cancel, restart watch, or a
 * clear error (with a GitHub link when the folder is read-only or this is a source checkout).
 */
export function UpdateBanner() {
  const {
    status, working, action, actionError, actionErrorCode, install: installUpdate, cancel, dismiss, refresh, clearActionError,
  } = useUpdate();
  const install = status?.install;
  const [hiddenError, setHiddenError] = useState<string | null>(null);
  const [watchTimedOut, setWatchTimedOut] = useState(false);
  const firstVersion = useRef<string | null>(null);
  const listRef = useRef<HTMLDivElement | null>(null);

  const currentVersion = status?.current_version ?? null;
  const restarting = install?.phase === 'restarting';

  useEffect(() => {
    if (!currentVersion) return;
    if (firstVersion.current === null) {
      firstVersion.current = currentVersion;
    } else if (firstVersion.current !== currentVersion) {
      // The backend already runs another version (started by the update helper): show its UI.
      window.location.reload();
    }
  }, [currentVersion]);

  // While restarting, watch /api/health: reload when the new version answers; if the old
  // version comes back after an outage, the swap was rolled back and /api/update has the reason.
  useEffect(() => {
    if (!restarting) {
      setWatchTimedOut(false);
      return;
    }
    if (watchTimedOut) return;
    let cancelled = false;
    let timer = 0;
    const started = Date.now();
    const oldVersion = firstVersion.current ?? currentVersion ?? '';
    let sawDown = false;
    let oldHealthy = 0;

    const tick = async () => {
      if (cancelled) return;
      try {
        const res = await fetch('/api/health', { cache: 'no-store' });
        if (res.ok) {
          const data = (await res.json()) as { version?: string };
          if (data.version && data.version !== oldVersion) {
            cancelled = true;
            window.location.reload();
            return;
          }
          if (sawDown) {
            oldHealthy += 1;
            if (oldHealthy >= OLD_VERSION_HEALTHY_TRIES) {
              cancelled = true;
              await refresh();
              return;
            }
          }
        }
      } catch {
        sawDown = true;
        oldHealthy = 0;
      }
      if (Date.now() - started > WATCH_GIVE_UP_MS) {
        setWatchTimedOut(true);
        await refresh();
        return;
      }
      timer = window.setTimeout(() => void tick(), WATCH_INTERVAL_MS);
    };

    timer = window.setTimeout(() => void tick(), WATCH_INTERVAL_MS);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [restarting, watchTimedOut]);

  // Keep the banner buttons visible on narrow windows when its content changes.
  const errorShown = Boolean(actionError || (install?.phase === 'error' && install.error && install.error !== hiddenError));
  useEffect(() => {
    if ((status?.available || working || restarting || errorShown) && listRef.current) {
      listRef.current.scrollLeft = 0;
    }
  }, [status?.available, working, restarting, errorShown]);

  if (!status || !install) return null;

  const installProblem = install.phase === 'error' ? install.error : null;
  const errorText = actionError ?? (installProblem && installProblem !== hiddenError ? installProblem : null);
  const errorCode = actionErrorCode ?? (install.phase === 'error' ? install.error_code : null);
  const available = status.available;
  const showError = Boolean(errorText) && !restarting && !working;
  const unavailableFromSource = !status.install_supported;
  const linkForError = errorText
    ? install.release_url ?? (errorCode === 'read_only' || errorCode === 'source_checkout' || errorCode === 'rolled_back' ? status.releases_url : null)
    : null;
  const canRetry = Boolean(available) && status.install_supported && errorCode !== 'read_only' && errorCode !== 'source_checkout';
  const notesUrl = available?.release_url ?? null;
  const progressPct = Math.round(Math.max(0, Math.min(1, install.progress || 0)) * 100);

  if (working) {
    const label = install.message || `Downloading FragClip ${install.target_version ?? ''}…`.trim();
    return (
      <div className="update-banner busy" role="status" aria-live="polite" ref={listRef}>
        <Spinner size={14} />
        <span className="update-text">
          <b>{label}</b>
          {install.phase === 'downloading' ? <span className="update-pct">{progressPct}%</span> : null}
        </span>
        <span className="update-bar" aria-hidden="true">
          <i style={{ width: `${install.phase === 'downloading' ? progressPct : 100}%` }} />
        </span>
        <button type="button" className="btn sm" onClick={() => void cancel()} disabled={action === 'cancel'}>
          {action === 'cancel' ? <Spinner size={13} /> : <CloseIcon size={12} />}
          Cancel
        </button>
      </div>
    );
  }

  if (restarting) {
    if (watchTimedOut) {
      return (
        <div className="update-banner bad" role="alert" ref={listRef}>
          <AlertIcon size={15} />
          <span className="update-text">
            <b>The update did not finish in time.</b> FragClip still answers with version {status.current_version}. Reload
            the page to continue; if the problem persists, download the release from GitHub.
          </span>
          <a className="btn sm" href={status.releases_url} target="_blank" rel="noreferrer">
            <ExternalIcon size={13} />
            GitHub Releases
          </a>
          <button type="button" className="btn sm primary" onClick={() => window.location.reload()}>
            <RotateIcon size={13} />
            Reload
          </button>
        </div>
      );
    }
    return (
      <div className="update-banner busy" role="status" aria-live="polite" ref={listRef}>
        <Spinner size={14} />
        <span className="update-text">
          <b>Restarting FragClip to finish the update…</b> This page reloads by itself when the new version is ready.
          If nothing happens, reload it manually in a few seconds.
        </span>
      </div>
    );
  }

  if (showError && errorText) {
    return (
      <div className="update-banner bad" role="alert" ref={listRef}>
        <AlertIcon size={15} />
        <span className="update-text">
          <b>Update not installed.</b> {errorText}
        </span>
        {linkForError ? (
          <a className="btn sm" href={linkForError} target="_blank" rel="noreferrer">
            <ExternalIcon size={13} />
            Open GitHub Releases
          </a>
        ) : null}
        {canRetry && available ? (
          <button type="button" className="btn sm" onClick={() => void installUpdate()} disabled={action === 'install'}>
            {action === 'install' ? <Spinner size={13} /> : <RotateIcon size={13} />}
            Try again
          </button>
        ) : null}
        {available ? (
          <button
            type="button"
            className="btn sm ghost"
            onClick={() => {
              if (actionError) clearActionError();
              if (installProblem) setHiddenError(installProblem);
              void dismiss(available.version);
            }}
            disabled={action === 'dismiss'}
          >
            Later
          </button>
        ) : null}
        <button
          type="button"
          className="btn sm ghost"
          title="Hide this message"
          aria-label="Hide this message"
          onClick={() => {
            if (actionError) clearActionError();
            if (installProblem) setHiddenError(installProblem);
          }}
        >
          <CloseIcon size={12} />
        </button>
      </div>
    );
  }

  if (!available) return null;

  return (
    <div className="update-banner" role="status" aria-live="polite" ref={listRef}>
      <SparkIcon size={15} />
      <span className="update-text">
        <b>FragClip {available.version} is available</b>
        {available.prerelease ? <span className="update-chip">pre-release</span> : null}
        {unavailableFromSource ? (
          <span className="update-note">
            Running from a source checkout: automatic install only works in the portable FragClip.exe build — get this
            release from GitHub.
          </span>
        ) : null}
      </span>
      <ReleaseNotesLink href={notesUrl} />
      {status.install_supported ? (
        <button
          type="button"
          className="btn sm primary"
          onClick={() => void installUpdate()}
          disabled={action === 'install'}
          title="Download, verify and install this update, then restart FragClip"
        >
          {action === 'install' ? <Spinner size={13} /> : <DownloadIcon size={13} />}
          Download and install
        </button>
      ) : (
        <a
          className="btn sm primary"
          href={status.releases_url}
          target="_blank"
          rel="noreferrer"
          title={status.install_blocked_reason ?? 'Open the GitHub Releases page in your browser'}
        >
          <ExternalIcon size={13} />
          Open GitHub Releases
        </a>
      )}
      <button type="button" className="btn sm ghost" onClick={() => void dismiss(available.version)} disabled={action === 'dismiss'}>
        Later
      </button>
    </div>
  );
}
