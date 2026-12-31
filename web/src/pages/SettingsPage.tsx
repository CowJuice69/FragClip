import { useEffect, useState, type FormEvent } from 'react';
import { api, toApiError } from '../api';
import { Spinner } from '../components/Feedback';
import {
  AlertIcon,
  BoltIcon,
  CheckIcon,
  DownloadIcon,
  GearIcon,
  InfoIcon,
  MonitorIcon,
  RotateIcon,
  SyncIcon,
  WrenchIcon,
} from '../components/Icons';
import { JobProgress } from '../components/JobParts';
import { useApp } from '../context/AppContext';
import { useToast } from '../context/ToastContext';
import { useSteamSync } from '../hooks/useSteamSync';
import type { InstallableTool, SteamCredentialsPayload } from '../types';
import { formatInt, isActiveJob, shortSteamId, timeAgo } from '../utils/format';

interface SteamErrors {
  steamid?: string;
  authCode?: string;
  shareCode?: string;
}

const STEAMID_RE = /^\d{17}$/;
const AUTH_CODE_RE = /^[A-Za-z0-9]{4}-[A-Za-z0-9]{5}-[A-Za-z0-9]{4}$/;
const SHARE_CODE_RE = /^CSGO-[A-Za-z0-9]{5}(?:-[A-Za-z0-9]{5}){4}$/i;

interface ToolRow {
  key: string;
  name: string;
  ok: boolean;
  detail: string;
  version: string | null;
  installable?: InstallableTool;
}

export function SettingsPage() {
  const { status, refreshStatus, jobs, trackJobs, refreshJobs } = useApp();
  const toast = useToast();
  const { syncing, sync } = useSteamSync();

  const [apiKey, setApiKey] = useState('');
  const [steamid, setSteamid] = useState('');
  const [authCode, setAuthCode] = useState('');
  const [shareCode, setShareCode] = useState('');
  const [errors, setErrors] = useState<SteamErrors>({});
  const [savingSteam, setSavingSteam] = useState(false);
  const [installing, setInstalling] = useState(false);
  const [refreshing, setRefreshing] = useState(false);

  useEffect(() => {
    void refreshStatus();
  }, [refreshStatus]);

  const handleRefresh = async () => {
    setRefreshing(true);
    await refreshStatus();
    setRefreshing(false);
  };

  const steam = status?.steam;
  const tools = status?.tools;

  const handleSaveSteam = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (savingSteam) return;

    const nextErrors: SteamErrors = {};
    const payload: SteamCredentialsPayload = {};

    const keyValue = apiKey.trim();
    if (keyValue) payload.api_key = keyValue;

    const steamidValue = steamid.trim();
    if (steamidValue) {
      if (!STEAMID_RE.test(steamidValue)) {
        nextErrors.steamid = 'SteamID64 has 17 numeric digits (e.g. 76561198000000000).';
      } else {
        payload.steamid = steamidValue;
      }
    }

    const authValue = authCode.trim();
    if (authValue) {
      if (!AUTH_CODE_RE.test(authValue)) {
        nextErrors.authCode = 'Expected format: AAAA-AAAAA-AAAA (with the hyphens).';
      } else {
        payload.auth_code = authValue;
      }
    }

    const shareValue = shareCode.trim();
    if (shareValue) {
      if (!SHARE_CODE_RE.test(shareValue)) {
        nextErrors.shareCode = 'Expected format: CSGO-XXXXX-XXXXX-XXXXX-XXXXX-XXXXX.';
      } else {
        payload.known_share_code = shareValue;
      }
    }

    setErrors(nextErrors);
    if (Object.keys(nextErrors).length > 0) return;

    if (Object.keys(payload).length === 0) {
      toast.info('Nothing to save', 'Fill in at least one field — blank fields are kept as they are.');
      return;
    }

    setSavingSteam(true);
    try {
      await api.putSteamCredentials(payload);
      toast.success('Credentials saved', 'Stored only on this PC. Sync to import your matches.');
      setApiKey('');
      setSteamid('');
      setAuthCode('');
      setShareCode('');
      await refreshStatus();
    } catch (error) {
      toast.error('Could not save the credentials', toApiError(error).detail);
    } finally {
      setSavingSteam(false);
    }
  };

  // ---- tools ----
  const toolRows: ToolRow[] = tools
    ? [
        {
          key: 'cs2',
          name: 'CS2',
          ok: Boolean(tools.cs2?.ok),
          detail: tools.cs2?.path ?? 'cs2.exe not found',
          version: tools.cs2?.version ?? null,
        },
        {
          key: 'steam',
          name: 'Steam running',
          ok: Boolean(tools.steam_running),
          detail: tools.steam_running
            ? 'Steam is open on this PC'
            : 'Steam is closed — open Steam before recording with HLAE',
          version: null,
        },
        {
          key: 'hlae',
          name: 'HLAE',
          ok: Boolean(tools.hlae?.ok),
          detail: tools.hlae?.path ?? 'HLAE.exe not found',
          version: tools.hlae?.version ?? null,
          installable: 'hlae',
        },
        {
          key: 'ffmpeg',
          name: 'FFmpeg',
          ok: Boolean(tools.ffmpeg?.ok),
          detail: tools.ffmpeg?.path ?? 'ffmpeg not found',
          version: tools.ffmpeg?.version ?? null,
          installable: 'ffmpeg',
        },
        {
          key: 'plugin',
          name: 'CS2 plugin',
          ok: Boolean(tools.plugin?.ok),
          detail: tools.plugin?.path ?? 'server.dll not found',
          version: null,
          installable: 'plugin',
        },
        {
          key: 'gpu',
          name: 'GPU',
          ok: Boolean(tools.gpu?.name),
          detail: tools.gpu?.name ?? 'No GPU detected',
          version: null,
        },
        {
          key: 'agent',
          name: 'Agent on PC',
          ok: Boolean(tools.agent?.online),
          detail: tools.agent?.online ? 'Local agent online' : 'Agent offline — start the FragClip agent on the PC',
          version: null,
        },
      ]
    : [];

  const missingTools = Boolean(
    tools && (!tools.hlae?.ok || !tools.ffmpeg?.ok || !tools.plugin?.ok),
  );
  const installJob = jobs.find((job) => job.type === 'tools_install' && isActiveJob(job)) ?? null;
  const latestInstall = jobs.find((job) => job.type === 'tools_install') ?? null;
  const lastInstallError = !installJob && latestInstall?.status === 'error' ? latestInstall : null;

  const handleInstall = async (reinstall?: InstallableTool) => {
    if (installing || installJob) return;
    setInstalling(true);
    try {
      const result = await api.installTools(reinstall ?? 'all', Boolean(reinstall));
      if (result.job) trackJobs([result.job]);
      if (reinstall) {
        toast.success('Reinstall queued', 'The latest version will be downloaded to data/tools/.');
      } else {
        toast.success('Tool install queued', 'HLAE, FFmpeg and the CS2 plugin will be downloaded to data/tools/.');
      }
      await refreshJobs();
    } catch (error) {
      toast.error('Could not start the installation', toApiError(error).detail);
    } finally {
      setInstalling(false);
    }
  };

  const keepPlaceholder = 'already configured (leave blank to keep)';

  return (
    <div className="page-scroll">
      <div className="top">
        <h1>Settings</h1>
        <span className="synced">Steam, recording tools and app information</span>
        <div className="grow" />
        <button type="button" className="btn sm" onClick={() => void handleRefresh()} disabled={refreshing}>
          <RotateIcon size={14} className={refreshing ? 'spin' : undefined} />
          Refresh status
        </button>
      </div>

      <div className="container settings-container">
        {!status ? (
          <div className="boot-inline">
            <Spinner size={22} label="Loading settings" />
            <span>Loading agent status…</span>
          </div>
        ) : (
          <>
            <div className="inline-alert info" role="note">
              <InfoIcon size={15} />
              <span>
                <b>You don't need to connect Steam to use FragClip.</b> The simplest way is to download the demo
                in CS2 (Watch → Your Matches → Download) and click <b>Import from CS2</b> on the Matches screen — or
                drag a <code>.dem</code> file / paste a share code. The credentials below are optional and
                are only used to sync matches automatically.
              </span>
            </div>

            {/* ============================= STEAM ============================= */}
            <section className="card sec" aria-labelledby="sec-steam-title">
              <div className="sec-head">
                <div className="sec-title">
                  <span className="sec-ic">
                    <MonitorIcon size={18} />
                  </span>
                  <div>
                    <h2 id="sec-steam-title">Automatic sync (Steam) — optional</h2>
                    <p>
                      With an API key, SteamID64 and Auth Code, FragClip fetches new Valve Matchmaking
                      matches on its own and downloads the demos. Everything is stored only on this PC.
                    </p>
                  </div>
                </div>
                <div className="sec-tools">
                  <span className={`schip ${steam?.configured ? 'ok' : 'warn'}`}>
                    <span className="d" aria-hidden="true" />
                    {steam?.configured ? 'Steam configured' : 'Optional · not configured'}
                  </span>
                  <button
                    type="button"
                    className="btn"
                    onClick={() => void sync()}
                    disabled={syncing}
                    title="Fetch new matches from Valve Matchmaking"
                  >
                    <SyncIcon size={15} spin={syncing} />
                    {syncing ? 'Syncing…' : 'Sync now'}
                  </button>
                </div>
              </div>

              {steam?.error ? (
                <div className="inline-alert bad" role="alert">
                  <AlertIcon size={15} />
                  <span>Last sync error: {steam.error}</span>
                </div>
              ) : null}

              <div className="steam-summary">
                <div className="summary-item">
                  <span className="summary-label">Player</span>
                  <span className="summary-value">
                    {status.user?.name?.trim() || '—'}
                    {steam?.steamid ? <span className="summary-sub"> · {shortSteamId(steam.steamid)}</span> : null}
                  </span>
                </div>
                <div className="summary-item">
                  <span className="summary-label">Last sync</span>
                  <span className="summary-value">
                    {steam?.last_sync_at ? timeAgo(steam.last_sync_at) : 'never synced'}
                  </span>
                </div>
                <div className="summary-item">
                  <span className="summary-label">Matches added</span>
                  <span className="summary-value">{formatInt(status.stats?.matches ?? 0)}</span>
                </div>
              </div>

              <form className="steam-form" onSubmit={(event) => void handleSaveSteam(event)} noValidate>
                <div className="form-grid form-grid-2">
                  <label className="field">
                    <span className="field-label">Steam API key</span>
                    <input
                      className="input"
                      type="password"
                      value={apiKey}
                      onChange={(event) => setApiKey(event.target.value)}
                      placeholder={steam?.api_key_set ? keepPlaceholder : 'Paste your Steam API key'}
                      autoComplete="new-password"
                      spellCheck={false}
                    />
                    <span className="field-state">
                      <span className={`sdot ${steam?.api_key_set ? 'ok' : 'pend'}`} aria-hidden="true" />
                      {steam?.api_key_set ? 'API key configured' : 'API key not configured'}
                    </span>
                    <span className="hint">
                      Create yours at{' '}
                      <a href="https://steamcommunity.com/dev/apikey" target="_blank" rel="noreferrer">
                        steamcommunity.com/dev/apikey
                      </a>{' '}
                      (any domain works, e.g. <code>localhost</code>).
                    </span>
                  </label>

                  <label className="field">
                    <span className="field-label">SteamID64</span>
                    <input
                      className="input"
                      type="text"
                      inputMode="numeric"
                      value={steamid}
                      onChange={(event) => {
                        setSteamid(event.target.value);
                        if (errors.steamid) setErrors((prev) => ({ ...prev, steamid: undefined }));
                      }}
                      placeholder={steam?.steamid ? keepPlaceholder : '76561198000000000'}
                      maxLength={24}
                      autoComplete="off"
                      spellCheck={false}
                    />
                    <span className="field-state">
                      <span className={`sdot ${steam?.steamid ? 'ok' : 'pend'}`} aria-hidden="true" />
                      {steam?.steamid ? (
                        <>
                          Current: <code>{steam.steamid}</code>
                        </>
                      ) : (
                        'SteamID64 not set'
                      )}
                    </span>
                    {errors.steamid ? (
                      <span className="error-text" role="alert">
                        {errors.steamid}
                      </span>
                    ) : (
                      <span className="hint">
                        It is 17 numeric digits. Copy it from{' '}
                        <a href="https://steamid.io" target="_blank" rel="noreferrer">
                          steamid.io
                        </a>{' '}
                        or from your Steam profile link.
                      </span>
                    )}
                  </label>

                  <label className="field">
                    <span className="field-label">Auth Code</span>
                    <input
                      className="input"
                      type="text"
                      value={authCode}
                      onChange={(event) => {
                        setAuthCode(event.target.value);
                        if (errors.authCode) setErrors((prev) => ({ ...prev, authCode: undefined }));
                      }}
                      placeholder={steam?.auth_code_set ? keepPlaceholder : 'AAAA-AAAAA-AAAA'}
                      autoComplete="off"
                      spellCheck={false}
                    />
                    <span className="field-state">
                      <span className={`sdot ${steam?.auth_code_set ? 'ok' : 'pend'}`} aria-hidden="true" />
                      {steam?.auth_code_set ? 'Auth Code set' : 'Auth Code not set'}
                    </span>
                    {errors.authCode ? (
                      <span className="error-text" role="alert">
                        {errors.authCode}
                      </span>
                    ) : (
                      <span className="hint">
                        At{' '}
                        <a href="https://help.steampowered.com" target="_blank" rel="noreferrer">
                          help.steampowered.com
                        </a>{' '}
                        → <b>Access to Your Match History</b>, copy the code in the
                        <code>AAAA-AAAAA-AAAA</code> format.
                      </span>
                    )}
                  </label>

                  <label className="field">
                    <span className="field-label">Known Share Code</span>
                    <input
                      className="input"
                      type="text"
                      value={shareCode}
                      onChange={(event) => {
                        setShareCode(event.target.value);
                        if (errors.shareCode) setErrors((prev) => ({ ...prev, shareCode: undefined }));
                      }}
                      placeholder={steam?.known_share_code ? keepPlaceholder : 'CSGO-XXXXX-XXXXX-XXXXX-XXXXX-XXXXX'}
                      autoComplete="off"
                      spellCheck={false}
                    />
                    <span className="field-state">
                      <span className={`sdot ${steam?.known_share_code ? 'ok' : 'pend'}`} aria-hidden="true" />
                      {steam?.known_share_code ? (
                        <>
                          Current: <code>{steam.known_share_code}</code>
                        </>
                      ) : (
                        'No starting code set'
                      )}
                    </span>
                    {errors.shareCode ? (
                      <span className="error-text" role="alert">
                        {errors.shareCode}
                      </span>
                    ) : (
                      <span className="hint">
                        In the same place (Steam Help → <b>Access to Your Match History</b>), copy the code of a
                        recent match (<code>CSGO-XXXXX-…</code>). Sync follows the chain from it.
                      </span>
                    )}
                  </label>
                </div>

                <div className="sec-actions">
                  <button type="submit" className="btn primary" disabled={savingSteam}>
                    {savingSteam ? <Spinner size={14} /> : <CheckIcon size={13} />}
                    {savingSteam ? 'Saving…' : 'Save credentials'}
                  </button>
                  <span className="hint sec-actions-hint">
                    <InfoIcon size={14} />
                    Secrets (API key and Auth Code) are stored only locally on this PC and are never returned
                    to the browser. Blank fields are kept as they are.
                  </span>
                </div>
              </form>
            </section>

            {/* ============================= TOOLS ============================= */}
            <section className="card sec" aria-labelledby="sec-tools-title">
              <div className="sec-head">
                <div className="sec-title">
                  <span className="sec-ic">
                    <WrenchIcon size={18} />
                  </span>
                  <div>
                    <h2 id="sec-tools-title">Tools</h2>
                    <p>What the agent found on this PC to record and assemble the clips.</p>
                  </div>
                </div>
                <div className="sec-tools">
                  <span className={`schip ${missingTools ? 'warn' : 'ok'}`}>
                    <span className="d" aria-hidden="true" />
                    {missingTools ? 'Tools pending' : 'All installed'}
                  </span>
                </div>
              </div>

              <div className="tools-list">
                {toolRows.map((row) => (
                  <div key={row.key} className="tool-row">
                    <span className={`tdot ${row.ok ? 'ok' : 'pend'}`} aria-hidden="true" />
                    <span className="tname">{row.name}</span>
                    <span className="tdetail" title={row.detail}>
                      {row.detail}
                    </span>
                    <span className={`tstate ${row.ok ? 'ok' : 'pend'}`}>{row.ok ? 'ok' : 'pending'}</span>
                    {row.version ? (
                      <span className="tver" title={row.version}>
                        {row.version}
                      </span>
                    ) : null}
                    {row.ok && row.installable ? (
                      <button
                        type="button"
                        className="btn sm ghost"
                        onClick={() => void handleInstall(row.installable)}
                        disabled={installing || Boolean(installJob)}
                        title={`Download and install ${row.name} again (useful after a CS2 patch)`}
                      >
                        Reinstall
                      </button>
                    ) : null}
                  </div>
                ))}
              </div>

              {installJob ? (
                <div className="install-progress">
                  <JobProgress job={installJob} verb="Installing" />
                </div>
              ) : null}

              {lastInstallError && !installJob ? (
                <div className="inline-alert bad" role="alert">
                  <AlertIcon size={15} />
                  <span>Last install failed: {lastInstallError.error ?? 'unknown error'}.</span>
                </div>
              ) : null}

              {missingTools ? (
                <div className="sec-actions">
                  <button
                    type="button"
                    className="btn primary"
                    onClick={() => void handleInstall()}
                    disabled={installing || Boolean(installJob)}
                  >
                    {installing || installJob ? <Spinner size={14} /> : <DownloadIcon size={15} />}
                    {installJob ? 'Installing tools…' : installing ? 'Starting…' : 'Install tools'}
                  </button>
                  <span className="hint sec-actions-hint">
                    Downloads HLAE, FFmpeg and the CS2 plugin to <code>data/tools/</code>. Progress shows up here and in the
                    Render queue.
                  </span>
                </div>
              ) : null}

              <div className="inline-note">
                <InfoIcon size={15} />
                <span>
                  The first render launches CS2 via HLAE (with <code>-insecure</code>) to record the demo and may take
                  longer on its first run. Close CS2 before rendering and keep Steam running.
                </span>
              </div>
            </section>

            {/* ============================= ABOUT ============================= */}
            <section className="card sec" aria-labelledby="sec-about-title">
              <div className="sec-head">
                <div className="sec-title">
                  <span className="sec-ic">
                    <BoltIcon size={17} />
                  </span>
                  <div>
                    <h2 id="sec-about-title">About</h2>
                    <p>FragClip — CS2 highlights generated on your own PC.</p>
                  </div>
                </div>
                <span className="version-chip">
                  <GearIcon size={13} />
                  version {status.version || '—'}
                </span>
              </div>

              <div className="about-grid">
                <div className="about-item">
                  <span className="about-label">Version</span>
                  <span className="about-value">FragClip {status.version || '—'}</span>
                </div>
                <div className="about-item">
                  <span className="about-label">API local</span>
                  <span className="about-value mono">http://127.0.0.1:8765</span>
                </div>
                <div className="about-item">
                  <span className="about-label">Data</span>
                  <span className="about-value">
                    Demos, clips, database and tools live in the project's <code>data/</code> folder — nothing leaves
                    your PC unless you export or share it.
                  </span>
                </div>
                <div className="about-item">
                  <span className="about-label">Interface</span>
                  <span className="about-value">
                    Local site (React + Vite) served by the FastAPI backend; in development it runs at{' '}
                    <code>http://localhost:5173</code> with a proxy to the API.
                  </span>
                </div>
              </div>
            </section>
          </>
        )}
      </div>
    </div>
  );
}
