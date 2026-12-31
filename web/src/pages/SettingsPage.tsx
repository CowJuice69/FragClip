import { useEffect, useRef, useState, type FormEvent } from 'react';
import { api, toApiError } from '../api';
import { Spinner } from '../components/Feedback';
import {
  AlertIcon,
  BoltIcon,
  CheckIcon,
  ChevronDownIcon,
  CloseIcon,
  DownloadIcon,
  GearIcon,
  InfoIcon,
  MonitorIcon,
  RotateIcon,
  SyncIcon,
  WrenchIcon,
} from '../components/Icons';
import { JobProgress } from '../components/JobParts';
import { SyncCodesStep } from '../components/SyncCodesStep';
import { UpdateSettings } from '../components/UpdateSettings';
import { useApp } from '../context/AppContext';
import { useToast } from '../context/ToastContext';
import { useSteamLogout } from '../hooks/useSteamAccount';
import { useSteamSync } from '../hooks/useSteamSync';
import type { InstallableTool, SteamCredentialsPayload } from '../types';
import { formatInt, initials, isActiveJob, shortSteamId, timeAgo } from '../utils/format';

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
  const { signingOut, signOut } = useSteamLogout();

  const [apiKey, setApiKey] = useState('');
  const [steamid, setSteamid] = useState('');
  const [authCode, setAuthCode] = useState('');
  const [shareCode, setShareCode] = useState('');
  const [errors, setErrors] = useState<SteamErrors>({});
  const [savingSteam, setSavingSteam] = useState(false);
  const [installing, setInstalling] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const scrolledToHash = useRef(false);

  useEffect(() => {
    void refreshStatus();
  }, [refreshStatus]);

  // Deep links from Matches (/ajustes#sync, /ajustes#advanced) scroll to the right section once it is rendered.
  useEffect(() => {
    if (!status || scrolledToHash.current) return;
    const hash = window.location.hash;
    if (!hash) return;
    const target = hash.slice(1);
    if (target === 'advanced') setAdvancedOpen(true);
    let tries = 0;
    const attempt = () => {
      const element = document.getElementById(target);
      if (element) {
        scrolledToHash.current = true;
        element.scrollIntoView({ block: 'start', behavior: 'smooth' });
      } else if (tries++ < 12) {
        window.setTimeout(attempt, 80);
      }
    };
    const timer = window.setTimeout(attempt, 60);
    return () => window.clearTimeout(timer);
  }, [status]);

  const handleRefresh = async () => {
    setRefreshing(true);
    await refreshStatus();
    setRefreshing(false);
  };

  const user = status?.user;
  const signedIn = Boolean(user?.signed_in && user.steamid);
  const steam = status?.steam;
  const tools = status?.tools;
  const syncForAccount = Boolean(signedIn && steam?.configured && steam.steamid === user?.steamid);
  const syncError = syncForAccount && steam?.error ? steam.error : null;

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
                <b>Steam sign-in is optional; FragClip never sees your password.</b> Sign in to list your recent matches
                with one click, or skip it and import from CS2, upload a <code>.dem</code> file or paste a share code —
                everything works without signing in.
              </span>
            </div>

            {/* ============================= STEAM ACCOUNT ============================= */}
            <section className="card sec" aria-labelledby="sec-account-title">
              <div className="sec-head">
                <div className="sec-title">
                  <span className="sec-ic">
                    <MonitorIcon size={18} />
                  </span>
                  <div>
                    <h2 id="sec-account-title">Steam account</h2>
                    <p>
                      Sign in through Steam to list your recent Valve Matchmaking matches on the Matches screen.
                      Sign-in happens on Steam's own page; FragClip only gets your public SteamID.
                    </p>
                  </div>
                </div>
                <div className="sec-tools">
                  <span className={`schip ${signedIn ? 'ok' : 'warn'}`}>
                    <span className="d" aria-hidden="true" />
                    {signedIn ? 'Signed in' : 'Not signed in'}
                  </span>
                </div>
              </div>

              {signedIn && user ? (
                <div className="account-row">
                  <div className="account-id">
                    <span className="account-avatar" aria-hidden="true">
                      {user.avatar ? <img src={user.avatar} alt="" referrerPolicy="no-referrer" /> : initials(user.name)}
                    </span>
                    <div className="account-txt">
                      <b>{user.name?.trim() || 'Steam player'}</b>
                      <span>
                        SteamID64 <code>{user.steamid}</code>
                      </span>
                    </div>
                  </div>
                  <button type="button" className="btn" onClick={() => void signOut()} disabled={signingOut}>
                    {signingOut ? <Spinner size={14} /> : <CloseIcon size={13} />}
                    {signingOut ? 'Signing out…' : 'Sign out'}
                  </button>
                  <p className="hint account-note">
                    <InfoIcon size={14} />
                    FragClip only stores your SteamID, public name and avatar from this sign-in. Signing out removes
                    them; your matches and clips stay on this PC.
                  </p>
                </div>
              ) : (
                <div className="account-row account-row-off">
                  <div className="sec-actions">
                    <a
                      className="btn primary"
                      href="/api/steam/login"
                      title="Sign in on Steam's own page — FragClip never sees your password"
                    >
                      Sign in through Steam
                    </a>
                    <span className="hint sec-actions-hint">
                      <InfoIcon size={14} />
                      <span>
                        Sign-in happens on Steam's own page; FragClip never sees your password and only gets your public
                        SteamID, name and avatar.
                      </span>
                    </span>
                  </div>
                  <p className="hint account-note">
                    Without signing in you can still import from CS2, upload a .dem file, paste a share code or use the
                    advanced API-key sync below.
                  </p>
                </div>
              )}
            </section>

            {/* ============================= SYNC CODES (OPTIONAL) ============================= */}
            <section className="card sec" id="sync" aria-labelledby="sec-sync-title">
              <div className="sec-head">
                <div className="sec-title">
                  <span className="sec-ic">
                    <SyncIcon size={18} />
                  </span>
                  <div>
                    <h2 id="sec-sync-title">
                      Keep my full match history in sync <span className="opt-chip">Optional</span>
                    </h2>
                    <p>
                      “Find my recent matches” already lists your latest matches without any codes. Add these three
                      codes only if you want FragClip to walk your older match history, on demand.
                    </p>
                  </div>
                </div>
                <div className="sec-tools">
                  <span className={`schip ${syncError ? 'bad' : syncForAccount ? 'ok' : 'warn'}`}>
                    <span className="d" aria-hidden="true" />
                    {syncError ? 'Needs updating' : syncForAccount ? 'Sync on' : 'Optional · not set up'}
                  </span>
                  {syncForAccount ? (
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
                  ) : null}
                </div>
              </div>

              {syncError ? (
                <div className="inline-alert bad" role="alert">
                  <AlertIcon size={15} />
                  <span>
                    <b>Sync stopped:</b> {syncError} Matches already found are kept; nothing is retried automatically until
                    you click <b>Save and continue</b> or <b>Sync now</b>.
                  </span>
                </div>
              ) : null}

              {signedIn && user ? (
                <SyncCodesStep steam={steam!} user={user} />
              ) : (
                <div className="inline-note">
                  <InfoIcon size={15} />
                  <span>
                    Sign in through Steam first — the sync uses your signed-in SteamID64, so you never type it. The
                    section unlocks right after sign-in.
                  </span>
                </div>
              )}

              {syncForAccount && steam?.last_sync_at ? (
                <p className="hint sync-last">
                  <CheckIcon size={11} /> Last sync {timeAgo(steam.last_sync_at)} · {formatInt(status.stats?.matches ?? 0)}{' '}
                  matches in your list.
                </p>
              ) : null}
            </section>

            {/* ============================= ADVANCED (manual API-key sync) ============================= */}
            <section className="card sec" id="advanced" aria-labelledby="sec-advanced-title">
              <div className="sec-head">
                <div className="sec-title">
                  <span className="sec-ic">
                    <GearIcon size={18} />
                  </span>
                  <div>
                    <h2 id="sec-advanced-title">Advanced</h2>
                    <p>
                      Manual automatic sync with an API key, Auth Code and share code — for advanced use. Here the
                      SteamID64 is typed by hand; if you are signed in, the guided Sync codes section above already
                      knows your SteamID64.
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

              <details
                className="adv-details"
                open={advancedOpen}
                onToggle={(event) => setAdvancedOpen(event.currentTarget.open)}
              >
                <summary>
                  <span>Automatic sync (Steam) — manual fields</span>
                  <ChevronDownIcon size={12} />
                </summary>
                <div className="adv-body">
                  <p className="hint adv-intro">
                    With an API key, SteamID64 and Auth Code, FragClip can walk the share-code chain from a known share
                    code (<code>GetNextMatchSharingCode</code>). Everything is stored only on this PC in the local
                    credentials file and is never returned to the browser.
                  </p>

                  <div className="steam-summary">
                    <div className="summary-item">
                      <span className="summary-label">Player</span>
                      <span className="summary-value">
                        {user?.name?.trim() || '—'}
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
                            It is 17 numeric digits. With Steam sign-in you never type it — this field is only for the
                            manual setup.
                          </span>
                        )}
                      </label>

                      <label className="field">
                        <span className="field-label">Auth Code</span>
                        <input
                          className="input"
                          type="password"
                          value={authCode}
                          onChange={(event) => {
                            setAuthCode(event.target.value);
                            if (errors.authCode) setErrors((prev) => ({ ...prev, authCode: undefined }));
                          }}
                          placeholder={steam?.auth_code_set ? keepPlaceholder : 'AAAA-AAAAA-AAAA'}
                          autoComplete="new-password"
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
                            On the same Steam Help page, copy the match token of a recent match
                            (<code>CSGO-XXXXX-…</code>). Sync follows the chain from it.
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
                </div>
              </details>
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

            {/* ============================= UPDATES ============================= */}
            <UpdateSettings />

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
