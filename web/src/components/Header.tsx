import { useEffect, useRef, useState } from 'react';
import { Link, NavLink } from 'react-router-dom';
import { useApp } from '../context/AppContext';
import { useSteamLogout } from '../hooks/useSteamAccount';
import { useSteamSync } from '../hooks/useSteamSync';
import type { UserStatus } from '../types';
import { formatInt, initials, shortSteamId } from '../utils/format';
import { Spinner } from './Feedback';
import {
  BoltIcon,
  CalendarIcon,
  ChevronDownIcon,
  ClapperIcon,
  GearIcon,
  QueueClockIcon,
  SparkIcon,
  SyncIcon,
} from './Icons';

function navClass({ isActive }: { isActive: boolean }): string | undefined {
  return isActive ? 'active' : undefined;
}

function UserMenu({ user }: { user: UserStatus }) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const { signingOut, signOut } = useSteamLogout();
  const userName = user.name?.trim() || 'Steam player';

  useEffect(() => {
    if (!open) return;
    const onPointer = (event: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) setOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', onPointer);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onPointer);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  return (
    <div className={`user user-signed${open ? ' open' : ''}`} ref={rootRef}>
      <button
        type="button"
        className="user-btn"
        onClick={() => setOpen((value) => !value)}
        aria-haspopup="menu"
        aria-expanded={open}
        title={user.steamid ? `Signed in with Steam · SteamID64 ${user.steamid}` : 'Signed in with Steam'}
      >
        <span className="avatar" aria-hidden="true">
          {user.avatar ? <img src={user.avatar} alt="" referrerPolicy="no-referrer" /> : initials(userName)}
        </span>
        <span className="user-txt">
          <span className="nm">{userName}</span>
          <span className="id">{shortSteamId(user.steamid, 'Steam account')}</span>
        </span>
        <ChevronDownIcon size={11} />
      </button>
      {open ? (
        <div className="user-menu" role="menu" aria-label="Steam account menu">
          <div className="um-head">
            <span className="um-name">{userName}</span>
            <span className="um-id">{user.steamid ?? 'SteamID unavailable'}</span>
          </div>
          <button
            type="button"
            role="menuitem"
            className="um-item"
            onClick={() => {
              setOpen(false);
              void signOut();
            }}
            disabled={signingOut}
          >
            {signingOut ? <Spinner size={12} /> : <BoltIcon size={13} />}
            {signingOut ? 'Signing out…' : 'Sign out'}
          </button>
          <p className="um-note">
            Signing out removes your SteamID, name and avatar from FragClip. Your matches and clips stay on this PC.
          </p>
        </div>
      ) : null}
    </div>
  );
}

export function Header() {
  const { status, matches, clips, activeJobsCount } = useApp();
  const { syncing, sync } = useSteamSync();

  const newCount = matches.filter((m) => m.status === 'new' || m.status === 'demo_ready').length;
  const clipsCount = clips.length;
  const tools = status?.tools;
  const toolsOk = Boolean(tools && tools.hlae?.ok && tools.ffmpeg?.ok && tools.cs2?.ok);
  const steam = status?.steam;
  const user = status?.user;
  const signedIn = Boolean(user?.signed_in && user.steamid);
  // the advanced API-key sync only runs when its codes were saved for the signed-in account
  const steamConfigured = Boolean(steam?.configured && (!signedIn || steam.steamid === user?.steamid));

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
          title="Fetch new matches from Valve Matchmaking with your saved sync codes"
        >
          <SyncIcon spin={syncing} />
          {syncing ? 'Syncing…' : 'Sync Steam'}
        </button>
      ) : null}

      {signedIn && user ? (
        <UserMenu user={user} />
      ) : (
        <a
          className="btn sm steam-signin"
          href="/api/steam/login"
          title="Sign in on Steam's own page — FragClip never sees your password"
        >
          Sign in through Steam
        </a>
      )}
    </header>
  );
}
