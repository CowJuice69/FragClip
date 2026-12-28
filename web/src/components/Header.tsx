import { Link, NavLink } from 'react-router-dom';
import { useApp } from '../context/AppContext';
import { useSteamSync } from '../hooks/useSteamSync';
import { formatInt, initials, shortSteamId } from '../utils/format';
import {
  BoltIcon,
  CalendarIcon,
  ClapperIcon,
  GearIcon,
  QueueClockIcon,
  SparkIcon,
  SyncIcon,
} from './Icons';

function navClass({ isActive }: { isActive: boolean }): string | undefined {
  return isActive ? 'active' : undefined;
}

export function Header() {
  const { status, matches, clips, activeJobsCount } = useApp();
  const { syncing, sync } = useSteamSync();

  const newCount = matches.filter((m) => m.status === 'new' || m.status === 'demo_ready').length;
  const clipsCount = clips.length;
  const tools = status?.tools;
  const toolsOk = Boolean(tools && tools.hlae?.ok && tools.ffmpeg?.ok && tools.cs2?.ok);
  const steamConfigured = Boolean(status?.steam?.configured);

  const userName = status?.user?.name?.trim() || null;
  const steamid = status?.user?.steamid ?? status?.steam?.steamid ?? null;
  const hasUser = Boolean(userName || steamid);

  return (
    <header className="hdr">
      <Link to="/partidas" className="brand" aria-label="FragClip — ir para Partidas">
        <div className="mark">
          <BoltIcon size={18} />
        </div>
        <div>
          <div className="name">FragClip</div>
          <div className="sub">CS2 Highlights</div>
        </div>
      </Link>

      <nav className="hnav" aria-label="Navegação principal">
        <NavLink to="/partidas" className={navClass}>
          <CalendarIcon />
          Partidas
          {newCount > 0 ? (
            <span className="badge">
              {formatInt(newCount)} {newCount === 1 ? 'nova' : 'novas'}
            </span>
          ) : null}
        </NavLink>
        <NavLink to="/biblioteca" className={navClass}>
          <ClapperIcon />
          Biblioteca
          {clipsCount > 0 ? <span className="badge ok">{formatInt(clipsCount)}</span> : null}
        </NavLink>
        <NavLink to="/fila" className={navClass}>
          <QueueClockIcon />
          Fila de render
          {activeJobsCount > 0 ? <span className="badge">{formatInt(activeJobsCount)}</span> : null}
        </NavLink>
        <NavLink to="/efeitos" className={navClass}>
          <SparkIcon />
          Efeitos
        </NavLink>
        <NavLink to="/ajustes" className={navClass}>
          <GearIcon />
          Ajustes
        </NavLink>
      </nav>

      <div className="hsp" />

      {!status ? (
        <div className="agent idle" title="Verificando o agente local…">
          <span className="dot" />
          <b>Agente</b> verificando…
        </div>
      ) : toolsOk ? (
        <div className="agent" title="Agente no PC online — HLAE, FFmpeg e CS2 prontos">
          <span className="dot" />
          <b>Agente</b> PC online <span className="extra">· HLAE ok</span>
        </div>
      ) : (
        <Link to="/ajustes" className="agent warn" title="Ferramentas pendentes — abrir Ajustes">
          <span className="dot" />
          <b>Ferramentas</b> pendentes
        </Link>
      )}

      {steamConfigured ? (
        <button
          type="button"
          className="btn sync-btn"
          onClick={() => void sync()}
          disabled={syncing}
          title="Buscar novas partidas na Valve Matchmaking (sincronização automática opcional)"
        >
          <SyncIcon spin={syncing} />
          {syncing ? 'Sincronizando…' : 'Sincronizar Steam'}
        </button>
      ) : null}

      {hasUser ? (
        <div className="user" title={steamid ? `SteamID64: ${steamid}` : undefined}>
          <div className="avatar" aria-hidden="true">
            {initials(userName)}
          </div>
          <div className="user-txt">
            <div className="nm">{userName ?? 'Jogador'}</div>
            <div className="id">{shortSteamId(steamid, 'Steam não vinculada')}</div>
          </div>
        </div>
      ) : (
        <Link to="/ajustes" className="user user-off" title="Sincronização automática com a Steam é opcional — configure em Ajustes">
          <div className="avatar" aria-hidden="true">
            ?
          </div>
          <div className="user-txt">
            <div className="nm">Steam opcional</div>
            <div className="id">Sync automática desligada</div>
          </div>
        </Link>
      )}
    </header>
  );
}
