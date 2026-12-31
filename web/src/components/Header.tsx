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
      <Link to="/partidas" className="brand" aria-label="FragClip — go to Matches">
        <div className="mark">
          <BoltIcon size={18} />
        </div>
        <div>
          <div className="name">FragClip</div>
          <div className="sub">CS2 Highlights</div>
        </div>
      </Link>

      <nav className="hnav" aria-label="Main navigation">
        <NavLink to="/partidas" className={navClass}>
          <CalendarIcon />
          Matches
          {newCount > 0 ? (
            <span className="badge">
              {formatInt(newCount)} new
            </span>
          ) : null}
        </NavLink>
        <NavLink to="/biblioteca" className={navClass}>
          <ClapperIcon />
          Library
          {clipsCount > 0 ? <span className="badge ok">{formatInt(clipsCount)}</span> : null}
        </NavLink>
        <NavLink to="/fila" className={navClass}>
          <QueueClockIcon />
          Render queue
          {activeJobsCount > 0 ? <span className="badge">{formatInt(activeJobsCount)}</span> : null}
        </NavLink>
        <NavLink to="/efeitos" className={navClass}>
          <SparkIcon />
          Effects
        </NavLink>
        <NavLink to="/ajustes" className={navClass}>
          <GearIcon />
          Settings
        </NavLink>
      </nav>

      <div className="hsp" />

      {!status ? (
        <div className="agent idle" title="Checking the local agent…">
          <span className="dot" />
          <b>Agent</b> checking…
        </div>
      ) : toolsOk ? (
        <div className="agent" title="PC agent online — HLAE, FFmpeg and CS2 ready">
          <span className="dot" />
          <b>Agent</b> PC online <span className="extra">· HLAE ok</span>
        </div>
      ) : (
        <Link to="/ajustes" className="agent warn" title="Tools pending — open Settings">
          <span className="dot" />
          <b>Tools</b> pending
        </Link>
      )}

      {steamConfigured ? (
        <button
          type="button"
          className="btn sync-btn"
          onClick={() => void sync()}
          disabled={syncing}
          title="Fetch new matches from Valve Matchmaking (optional automatic sync)"
        >
          <SyncIcon spin={syncing} />
          {syncing ? 'Syncing…' : 'Sync Steam'}
        </button>
      ) : null}

      {hasUser ? (
        <div className="user" title={steamid ? `SteamID64: ${steamid}` : undefined}>
          <div className="avatar" aria-hidden="true">
            {initials(userName)}
          </div>
          <div className="user-txt">
            <div className="nm">{userName ?? 'Player'}</div>
            <div className="id">{shortSteamId(steamid, 'Steam not linked')}</div>
          </div>
        </div>
      ) : (
        <Link to="/ajustes" className="user user-off" title="Automatic Steam sync is optional — set it up in Settings">
          <div className="avatar" aria-hidden="true">
            ?
          </div>
          <div className="user-txt">
            <div className="nm">Steam optional</div>
            <div className="id">Auto sync off</div>
          </div>
        </Link>
      )}
    </header>
  );
}
