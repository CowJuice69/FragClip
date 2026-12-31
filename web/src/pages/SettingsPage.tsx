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
        nextErrors.steamid = 'O SteamID64 tem 17 dígitos numéricos (ex.: 76561198000000000).';
      } else {
        payload.steamid = steamidValue;
      }
    }

    const authValue = authCode.trim();
    if (authValue) {
      if (!AUTH_CODE_RE.test(authValue)) {
        nextErrors.authCode = 'Formato esperado: AAAA-AAAAA-AAAA (com os hífens).';
      } else {
        payload.auth_code = authValue;
      }
    }

    const shareValue = shareCode.trim();
    if (shareValue) {
      if (!SHARE_CODE_RE.test(shareValue)) {
        nextErrors.shareCode = 'Formato esperado: CSGO-XXXXX-XXXXX-XXXXX-XXXXX-XXXXX.';
      } else {
        payload.known_share_code = shareValue;
      }
    }

    setErrors(nextErrors);
    if (Object.keys(nextErrors).length > 0) return;

    if (Object.keys(payload).length === 0) {
      toast.info('Nada para salvar', 'Preencha ao menos um campo — os que ficarem em branco são mantidos como estão.');
      return;
    }

    setSavingSteam(true);
    try {
      await api.putSteamCredentials(payload);
      toast.success('Credenciais salvas', 'Guardadas apenas neste PC. Sincronize para importar suas partidas.');
      setApiKey('');
      setSteamid('');
      setAuthCode('');
      setShareCode('');
      await refreshStatus();
    } catch (error) {
      toast.error('Não foi possível salvar as credenciais', toApiError(error).detail);
    } finally {
      setSavingSteam(false);
    }
  };

  // ---- ferramentas ----
  const toolRows: ToolRow[] = tools
    ? [
        {
          key: 'cs2',
          name: 'CS2',
          ok: Boolean(tools.cs2?.ok),
          detail: tools.cs2?.path ?? 'cs2.exe não encontrado',
          version: tools.cs2?.version ?? null,
        },
        {
          key: 'steam',
          name: 'Steam rodando',
          ok: Boolean(tools.steam_running),
          detail: tools.steam_running
            ? 'Steam aberta neste PC'
            : 'Steam fechada — abra a Steam antes de gravar com o HLAE',
          version: null,
        },
        {
          key: 'hlae',
          name: 'HLAE',
          ok: Boolean(tools.hlae?.ok),
          detail: tools.hlae?.path ?? 'HLAE.exe não encontrado',
          version: tools.hlae?.version ?? null,
          installable: 'hlae',
        },
        {
          key: 'ffmpeg',
          name: 'FFmpeg',
          ok: Boolean(tools.ffmpeg?.ok),
          detail: tools.ffmpeg?.path ?? 'ffmpeg não encontrado',
          version: tools.ffmpeg?.version ?? null,
          installable: 'ffmpeg',
        },
        {
          key: 'plugin',
          name: 'Plugin CS2',
          ok: Boolean(tools.plugin?.ok),
          detail: tools.plugin?.path ?? 'server.dll não encontrado',
          version: null,
          installable: 'plugin',
        },
        {
          key: 'gpu',
          name: 'GPU',
          ok: Boolean(tools.gpu?.name),
          detail: tools.gpu?.name ?? 'Nenhuma GPU detectada',
          version: null,
        },
        {
          key: 'agent',
          name: 'Agente no PC',
          ok: Boolean(tools.agent?.online),
          detail: tools.agent?.online ? 'Agente local online' : 'Agente offline — inicie o agente do FragClip no PC',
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
        toast.success('Reinstalação na fila', 'A versão mais recente será baixada para data/tools/.');
      } else {
        toast.success('Instalação das ferramentas na fila', 'HLAE, FFmpeg e plugin do CS2 serão baixados para data/tools/.');
      }
      await refreshJobs();
    } catch (error) {
      toast.error('Não foi possível iniciar a instalação', toApiError(error).detail);
    } finally {
      setInstalling(false);
    }
  };

  const keepPlaceholder = 'já configurado (deixe em branco para manter)';

  return (
    <div className="page-scroll">
      <div className="top">
        <h1>Ajustes</h1>
        <span className="synced">Steam, ferramentas de gravação e informações do app</span>
        <div className="grow" />
        <button type="button" className="btn sm" onClick={() => void handleRefresh()} disabled={refreshing}>
          <RotateIcon size={14} className={refreshing ? 'spin' : undefined} />
          Atualizar status
        </button>
      </div>

      <div className="container settings-container">
        {!status ? (
          <div className="boot-inline">
            <Spinner size={22} label="Carregando ajustes" />
            <span>Carregando status do agente…</span>
          </div>
        ) : (
          <>
            <div className="inline-alert info" role="note">
              <InfoIcon size={15} />
              <span>
                <b>Você não precisa conectar a Steam para usar o FragClip.</b> O jeito mais simples é baixar a demo
                pelo CS2 (Watch → Your Matches → Download) e clicar em <b>Importar do CS2</b> na tela Partidas — ou
                arrastar um arquivo <code>.dem</code> / colar um share code. As credenciais abaixo são opcionais e
                servem apenas para sincronizar partidas automaticamente.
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
                    <h2 id="sec-steam-title">Sincronização automática (Steam) — opcional</h2>
                    <p>
                      Com API key, SteamID64 e Auth Code o FragClip busca sozinho as partidas novas da Valve
                      Matchmaking e baixa as demos. Tudo fica salvo apenas neste PC.
                    </p>
                  </div>
                </div>
                <div className="sec-tools">
                  <span className={`schip ${steam?.configured ? 'ok' : 'warn'}`}>
                    <span className="d" aria-hidden="true" />
                    {steam?.configured ? 'Steam configurada' : 'Opcional · não configurada'}
                  </span>
                  <button
                    type="button"
                    className="btn"
                    onClick={() => void sync()}
                    disabled={syncing}
                    title="Buscar novas partidas na Valve Matchmaking"
                  >
                    <SyncIcon size={15} spin={syncing} />
                    {syncing ? 'Sincronizando…' : 'Sincronizar agora'}
                  </button>
                </div>
              </div>

              {steam?.error ? (
                <div className="inline-alert bad" role="alert">
                  <AlertIcon size={15} />
                  <span>Último erro de sincronização: {steam.error}</span>
                </div>
              ) : null}

              <div className="steam-summary">
                <div className="summary-item">
                  <span className="summary-label">Jogador</span>
                  <span className="summary-value">
                    {status.user?.name?.trim() || '—'}
                    {steam?.steamid ? <span className="summary-sub"> · {shortSteamId(steam.steamid)}</span> : null}
                  </span>
                </div>
                <div className="summary-item">
                  <span className="summary-label">Última sincronização</span>
                  <span className="summary-value">
                    {steam?.last_sync_at ? timeAgo(steam.last_sync_at) : 'nunca sincronizada'}
                  </span>
                </div>
                <div className="summary-item">
                  <span className="summary-label">Partidas cadastradas</span>
                  <span className="summary-value">{formatInt(status.stats?.matches ?? 0)}</span>
                </div>
              </div>

              <form className="steam-form" onSubmit={(event) => void handleSaveSteam(event)} noValidate>
                <div className="form-grid form-grid-2">
                  <label className="field">
                    <span className="field-label">API key da Steam</span>
                    <input
                      className="input"
                      type="password"
                      value={apiKey}
                      onChange={(event) => setApiKey(event.target.value)}
                      placeholder={steam?.api_key_set ? keepPlaceholder : 'Cole sua API key da Steam'}
                      autoComplete="new-password"
                      spellCheck={false}
                    />
                    <span className="field-state">
                      <span className={`sdot ${steam?.api_key_set ? 'ok' : 'pend'}`} aria-hidden="true" />
                      {steam?.api_key_set ? 'API key configurada' : 'API key não configurada'}
                    </span>
                    <span className="hint">
                      Crie a sua em{' '}
                      <a href="https://steamcommunity.com/dev/apikey" target="_blank" rel="noreferrer">
                        steamcommunity.com/dev/apikey
                      </a>{' '}
                      (pode usar qualquer domínio, ex.: <code>localhost</code>).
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
                          Atual: <code>{steam.steamid}</code>
                        </>
                      ) : (
                        'SteamID64 não informado'
                      )}
                    </span>
                    {errors.steamid ? (
                      <span className="error-text" role="alert">
                        {errors.steamid}
                      </span>
                    ) : (
                      <span className="hint">
                        São 17 dígitos numéricos. Copie de{' '}
                        <a href="https://steamid.io" target="_blank" rel="noreferrer">
                          steamid.io
                        </a>{' '}
                        ou do link do seu perfil Steam.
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
                      {steam?.auth_code_set ? 'Auth Code configurado' : 'Auth Code não configurado'}
                    </span>
                    {errors.authCode ? (
                      <span className="error-text" role="alert">
                        {errors.authCode}
                      </span>
                    ) : (
                      <span className="hint">
                        Em{' '}
                        <a href="https://help.steampowered.com" target="_blank" rel="noreferrer">
                          help.steampowered.com
                        </a>{' '}
                        → <b>Acesso ao histórico de partidas</b> (Access to Your Match History), copie o código no
                        formato <code>AAAA-AAAAA-AAAA</code>.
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
                          Atual: <code>{steam.known_share_code}</code>
                        </>
                      ) : (
                        'Nenhum código inicial configurado'
                      )}
                    </span>
                    {errors.shareCode ? (
                      <span className="error-text" role="alert">
                        {errors.shareCode}
                      </span>
                    ) : (
                      <span className="hint">
                        No mesmo local (Steam Help → <b>Access to Your Match History</b>), copie o código de uma
                        partida recente (<code>CSGO-XXXXX-…</code>). A sincronização segue a cadeia a partir dele.
                      </span>
                    )}
                  </label>
                </div>

                <div className="sec-actions">
                  <button type="submit" className="btn primary" disabled={savingSteam}>
                    {savingSteam ? <Spinner size={14} /> : <CheckIcon size={13} />}
                    {savingSteam ? 'Salvando…' : 'Salvar credenciais'}
                  </button>
                  <span className="hint sec-actions-hint">
                    <InfoIcon size={14} />
                    Os segredos (API key e Auth Code) são armazenados apenas localmente neste PC e nunca são devolvidos
                    ao navegador. Campos em branco são mantidos como estão.
                  </span>
                </div>
              </form>
            </section>

            {/* ============================= FERRAMENTAS ============================= */}
            <section className="card sec" aria-labelledby="sec-tools-title">
              <div className="sec-head">
                <div className="sec-title">
                  <span className="sec-ic">
                    <WrenchIcon size={18} />
                  </span>
                  <div>
                    <h2 id="sec-tools-title">Ferramentas</h2>
                    <p>O que o agente encontrou neste PC para gravar e montar os clipes.</p>
                  </div>
                </div>
                <div className="sec-tools">
                  <span className={`schip ${missingTools ? 'warn' : 'ok'}`}>
                    <span className="d" aria-hidden="true" />
                    {missingTools ? 'Ferramentas pendentes' : 'Tudo instalado'}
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
                    <span className={`tstate ${row.ok ? 'ok' : 'pend'}`}>{row.ok ? 'ok' : 'pendente'}</span>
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
                        title={`Baixar e instalar ${row.name} de novo (útil depois de um patch do CS2)`}
                      >
                        Reinstalar
                      </button>
                    ) : null}
                  </div>
                ))}
              </div>

              {installJob ? (
                <div className="install-progress">
                  <JobProgress job={installJob} verb="Instalando" />
                </div>
              ) : null}

              {lastInstallError && !installJob ? (
                <div className="inline-alert bad" role="alert">
                  <AlertIcon size={15} />
                  <span>Última instalação falhou: {lastInstallError.error ?? 'erro desconhecido'}.</span>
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
                    {installJob ? 'Instalando ferramentas…' : installing ? 'Iniciando…' : 'Instalar ferramentas'}
                  </button>
                  <span className="hint sec-actions-hint">
                    Baixa HLAE, FFmpeg e o plugin do CS2 para <code>data/tools/</code>. O progresso aparece aqui e na
                    Fila de render.
                  </span>
                </div>
              ) : null}

              <div className="inline-note">
                <InfoIcon size={15} />
                <span>
                  O primeiro render abre o CS2 via HLAE (modo <code>-insecure</code>) para gravar a demo e pode demorar
                  mais na primeira execução. Feche o CS2 antes de renderizar e mantenha a Steam aberta.
                </span>
              </div>
            </section>

            {/* ============================= SOBRE ============================= */}
            <section className="card sec" aria-labelledby="sec-about-title">
              <div className="sec-head">
                <div className="sec-title">
                  <span className="sec-ic">
                    <BoltIcon size={17} />
                  </span>
                  <div>
                    <h2 id="sec-about-title">Sobre</h2>
                    <p>FragClip — highlights de CS2 gerados no seu próprio PC.</p>
                  </div>
                </div>
                <span className="version-chip">
                  <GearIcon size={13} />
                  versão {status.version || '—'}
                </span>
              </div>

              <div className="about-grid">
                <div className="about-item">
                  <span className="about-label">Versão</span>
                  <span className="about-value">FragClip {status.version || '—'}</span>
                </div>
                <div className="about-item">
                  <span className="about-label">API local</span>
                  <span className="about-value mono">http://127.0.0.1:8765</span>
                </div>
                <div className="about-item">
                  <span className="about-label">Dados</span>
                  <span className="about-value">
                    Demos, clipes, banco e ferramentas ficam na pasta <code>data/</code> do projeto — nada sai do seu
                    PC sem você exportar ou compartilhar.
                  </span>
                </div>
                <div className="about-item">
                  <span className="about-label">Interface</span>
                  <span className="about-value">
                    Site local (React + Vite) servido pelo backend FastAPI; em desenvolvimento roda em{' '}
                    <code>http://localhost:5173</code> com proxy para a API.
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
