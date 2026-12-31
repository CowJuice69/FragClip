import { useState } from 'react';
import { api, toApiError } from '../api';
import { useToast } from '../context/ToastContext';
import { useUpdate } from '../context/UpdateContext';
import { timeAgo } from '../utils/format';
import { AlertIcon, DownloadIcon, ExternalIcon, InfoIcon, RotateIcon, SparkIcon } from './Icons';
import { Spinner } from './Feedback';

/** Settings → Updates: current version, automatic check switch, manual check and install. */
export function UpdateSettings() {
  const u = useUpdate();
  const toast = useToast();
  const [saving, setSaving] = useState(false);
  const status = u.status;
  const install = status?.install;
  const phase = install?.phase ?? 'idle';
  const working = u.working;
  const restarting = phase === 'restarting';
  const latest = status?.latest ?? null;
  const errorText = u.actionError ?? (phase === 'error' ? install?.error ?? null : null);
  const errorCode = u.actionErrorCode ?? (phase === 'error' ? install?.error_code ?? null : null);
  const errorLink = errorText
    ? install?.release_url ??
      (errorCode === 'read_only' || errorCode === 'source_checkout' || errorCode === 'rolled_back' ? status?.releases_url ?? null : null)
    : null;
  const progressPct = Math.round(Math.max(0, Math.min(1, install?.progress ?? 0)) * 100);
  const notesUrl = latest?.release_url ?? null;

  const toggleAuto = async (value: boolean) => {
    setSaving(true);
    try {
      await api.putSettings({ auto_check_updates: value });
      toast.success(
        value ? 'Automatic update checks on' : 'Automatic update checks off',
        value ? 'FragClip asks GitHub for new releases at most once every 6 hours.' : 'FragClip only checks when you click “Check for updates”.',
      );
      await u.refresh();
    } catch (error) {
      toast.error('Could not save the setting', toApiError(error).detail);
    } finally {
      setSaving(false);
    }
  };

  let chipText = 'Not checked yet';
  let chipTone = 'warn';
  if (errorText) {
    chipText = 'Update failed';
    chipTone = 'bad';
  } else if (working || restarting) {
    chipText = restarting ? 'Restarting' : 'Updating';
    chipTone = 'warn';
  } else if (latest) {
    chipText = 'Update available';
    chipTone = 'warn';
  } else if (status?.last_check_error) {
    chipText = 'Check unavailable';
    chipTone = 'warn';
  } else if (status?.checked_at) {
    chipText = 'Up to date';
    chipTone = 'ok';
  }

  return (
    <section className="card sec" id="updates" aria-labelledby="sec-updates-title">
      <div className="sec-head">
        <div className="sec-title">
          <span className="sec-ic">
            <SparkIcon size={18} />
          </span>
          <div>
            <h2 id="sec-updates-title">Updates</h2>
            <p>
              FragClip can check GitHub Releases for a newer version. The check sends nothing about you or this PC — only a
              generic <code>FragClip-updater</code> user agent.
            </p>
          </div>
        </div>
        <div className="sec-tools">
          <span className={`schip ${chipTone}`}>
            <span className="d" aria-hidden="true" />
            {chipText}
          </span>
          <button type="button" className="btn" onClick={() => void u.check()} disabled={u.checking || working || restarting}>
            <RotateIcon size={14} className={u.checking ? 'spin' : undefined} />
            {u.checking ? 'Checking…' : 'Check for updates'}
          </button>
        </div>
      </div>

      <label className="switch-row">
        <input
          type="checkbox"
          className="switch-input"
          checked={status?.auto_check ?? true}
          disabled={saving || !status}
          onChange={(event) => void toggleAuto(event.target.checked)}
        />
        <span className="switch-track" aria-hidden="true" />
        <span className="switch-text">
          <b>Check for updates automatically</b>
          <span className="hint">
            One background request to GitHub shortly after FragClip starts, at most once every 6 hours. Turn it off to check
            only when you click <b>Check for updates</b>.
          </span>
        </span>
      </label>

      {!status ? (
        <div className="boot-inline">
          <Spinner size={18} label="Loading update status" />
          <span>Loading update status…</span>
        </div>
      ) : (
        <>
          {u.checkError ? (
            <div className="inline-alert bad" role="alert">
              <AlertIcon size={15} />
              <span>
                <b>Could not check for updates.</b> {u.checkError}
              </span>
            </div>
          ) : null}

          {errorText ? (
            <div className="inline-alert bad" role="alert">
              <AlertIcon size={15} />
              <span>
                <b>{errorCode === 'rolled_back' ? 'Update rolled back.' : 'Update not installed.'}</b> {errorText}
                {errorLink ? (
                  <>
                    {' '}
                    <a href={errorLink} target="_blank" rel="noreferrer">
                      Open GitHub Releases <ExternalIcon size={11} />
                    </a>
                  </>
                ) : null}
              </span>
            </div>
          ) : null}

          {working && install ? (
            <div className="update-progress" role="status" aria-live="polite">
              <div className="update-progress-head">
                <Spinner size={14} />
                <span>
                  {install.message || `Downloading FragClip ${install.target_version ?? ''}…`.trim()}
                  {phase === 'downloading' ? <span className="update-pct"> {progressPct}%</span> : null}
                </span>
                <button type="button" className="btn sm" onClick={() => void u.cancel()} disabled={u.action === 'cancel'}>
                  {u.action === 'cancel' ? <Spinner size={13} /> : null}
                  Cancel
                </button>
              </div>
              <div className="bar" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={phase === 'downloading' ? progressPct : 100}>
                <i style={{ width: `${phase === 'downloading' ? progressPct : 100}%` }} />
              </div>
            </div>
          ) : null}

          {restarting ? (
            <div className="inline-note">
              <Spinner size={14} />
              <span>
                Restarting FragClip to finish the update. The app closes for a few seconds, swaps its program files and starts
                again on its own; this page reloads with the new version. Your clips, demos, settings and tools are not touched.
              </span>
            </div>
          ) : null}

          {latest && !working && !restarting ? (
            <div className="update-card">
              <div className="update-card-head">
                <SparkIcon size={15} />
                <span>
                  <b>FragClip {latest.version} is available</b>
                  {latest.prerelease ? <span className="update-chip">pre-release</span> : null}
                  {latest.published_at ? <span className="hint"> · published {timeAgo(latest.published_at)}</span> : null}
                </span>
                {notesUrl ? (
                  <a className="update-link" href={notesUrl} target="_blank" rel="noreferrer">
                    Release notes <ExternalIcon size={12} />
                  </a>
                ) : null}
              </div>
              {status.install_supported ? (
                <>
                  <div className="sec-actions">
                    <button
                      type="button"
                      className="btn primary"
                      onClick={() => void u.install()}
                      disabled={u.action === 'install'}
                      title="Download, verify and install this update, then restart FragClip"
                    >
                      {u.action === 'install' ? <Spinner size={14} /> : <DownloadIcon size={15} />}
                      Download and install
                    </button>
                    <span className="hint sec-actions-hint">
                      <InfoIcon size={14} />
                      <span>
                        FragClip downloads <code>FragClip-{latest.version}-win64.zip</code> from GitHub, checks its SHA-256
                        checksum against the release digest and <code>SHA256SUMS.txt</code>, and then restarts itself to swap
                        only its program files. Close Counter-Strike 2 and wait for running jobs first.
                      </span>
                    </span>
                  </div>
                  {status.dismissed_version === latest.version ? (
                    <p className="hint">
                      Hidden from the top banner with “Later”. It will show again only for a newer release.
                    </p>
                  ) : null}
                </>
              ) : (
                <>
                  <div className="inline-note">
                    <InfoIcon size={15} />
                    <span>{status.install_blocked_reason}</span>
                  </div>
                  <div className="sec-actions">
                    <a className="btn primary" href={status.releases_url} target="_blank" rel="noreferrer">
                      <ExternalIcon size={14} />
                      Open GitHub Releases
                    </a>
                    <span className="hint sec-actions-hint">
                      <InfoIcon size={14} />
                      <span>
                        Download <code>FragClip-{latest.version}-win64.zip</code> from GitHub and extract it over the old
                        program files; your <code>data\</code> and <code>config\</code> folders are kept.
                      </span>
                    </span>
                  </div>
                </>
              )}
            </div>
          ) : null}

          {!latest && !working && !restarting ? (
            <p className="hint update-last">
              {status.last_check_error
                ? status.last_check_error
                : status.checked_at
                  ? `FragClip ${status.current_version} is up to date. Last checked ${timeAgo(status.checked_at)}.`
                  : `You are running FragClip ${status.current_version}. Click “Check for updates” to ask GitHub for the newest release.`}
            </p>
          ) : null}
        </>
      )}
    </section>
  );
}
