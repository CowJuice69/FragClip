import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom';
import { Spinner } from '../components/Feedback';
import {
  AlertIcon,
  CalendarIcon,
  CheckIcon,
  ClapperIcon,
  ClockIcon,
  CloseIcon,
  FolderIcon,
  PlayIcon,
  SearchIcon,
  SyncIcon,
  UploadIcon,
} from '../components/Icons';
import { MapThumb } from '../components/MapArt';
import { StatusPill } from '../components/StatusPill';
import { useApp } from '../context/AppContext';
import { useToast } from '../context/ToastContext';
import { useCs2Import } from '../hooks/useCs2Import';
import { useMatchDetail } from '../hooks/useMatchDetail';
import { useFindRecentMatches } from '../hooks/useSteamAccount';
import { useUploadDemo } from '../hooks/useUploadDemo';
import type { MatchSummary } from '../types';
import { STEAM_LOGIN_ERRORS } from '../utils/steam';
import {
  formatAdr,
  formatInt,
  formatMatchDate,
  formatNumber,
  formatScore,
  matchTitle,
  modeKey,
  modeLabel,
  normalizeText,
  prettyMapName,
  timeAgo,
} from '../utils/format';
import { MatchDetailPanel } from './match/MatchDetailPanel';
import { ShareCodeModal } from './match/ShareCodeModal';

type ModeFilter = 'all' | 'competitivo' | 'wingman' | 'premier';

const MODE_FILTERS: { key: ModeFilter; label: string }[] = [
  { key: 'all', label: 'All' },
  { key: 'competitivo', label: 'Competitive' },
  { key: 'wingman', label: 'Wingman' },
  { key: 'premier', label: 'Premier' },
];

function resultClass(result: MatchSummary['result']): 'win' | 'loss' | 'tie' {
  if (result === 'win') return 'win';
  if (result === 'loss') return 'loss';
  return 'tie';
}

function MatchCard({ match, selected }: { match: MatchSummary; selected: boolean }) {
  const title = matchTitle(match);
  const kdaKnown = match.kills !== null || match.deaths !== null || match.assists !== null;
  const kdaText = [
    `${formatNumber(match.kills, '0')}/${formatNumber(match.deaths, '0')}/${formatNumber(match.assists, '0')}`,
    match.adr !== null && match.adr !== undefined ? `ADR ${formatAdr(match.adr)}` : null,
  ]
    .filter(Boolean)
    .join(' · ');

  return (
    <Link
      to={`/partidas/${encodeURIComponent(match.id)}`}
      className={`match${selected ? ' sel' : ''}`}
      aria-current={selected ? 'true' : undefined}
    >
      <MapThumb mapKey={match.map} mapName={title} />
      <span className="minfo">
        <span className="mline1">
          <span className="mname" title={title}>
            {title}
          </span>
          {match.mode ? <span className="mmode">{modeLabel(match.mode)}</span> : null}
          <span className="mdate">{formatMatchDate(match.played_at ?? match.created_at)}</span>
        </span>
        <span className="mline2">
          <span className={`score ${resultClass(match.result)}`}>{formatScore(match.score_us, match.score_them)}</span>
          {kdaKnown || (match.adr !== null && match.adr !== undefined) ? (
            <span className="kda" title={kdaText}>
              {kdaKnown ? (
                <>
                  <b>{formatNumber(match.kills, '0')}</b>/{formatNumber(match.deaths, '0')}/
                  {formatNumber(match.assists, '0')}
                </>
              ) : null}
              {match.adr !== null && match.adr !== undefined ? (
                <>
                  {kdaKnown ? ' · ' : ''}
                  ADR {formatAdr(match.adr)}
                </>
              ) : null}
            </span>
          ) : null}
          <StatusPill status={match.status} clipsCount={match.clips_count ?? 0} />
        </span>
      </span>
    </Link>
  );
}

export function MatchesPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const location = useLocation();
  const toast = useToast();
  const {
    status,
    matches,
    matchesLoaded,
    matchesError,
    refreshMatches,
    refreshStatus,
    refreshTick,
  } = useApp();
  const { uploading, upload } = useUploadDemo();
  const { importing, importFromCs2 } = useCs2Import();
  const { finding, error: recentError, clearError: clearRecentError, findRecent } = useFindRecentMatches();

  const user = status?.user;
  const signedIn = Boolean(user?.signed_in && user.steamid);
  const steamConfigured = Boolean(status?.steam?.configured);
  const syncConfiguredForAccount = Boolean(steamConfigured && (!signedIn || status?.steam?.steamid === user?.steamid));
  const syncError = syncConfiguredForAccount && status?.steam?.error ? status.steam.error : null;

  // Steam sign-in comes back to /partidas?steam=connected or ?steam_error=<code>: show it once, then clean the URL.
  const handledSearch = useRef<string | null>(null);
  useEffect(() => {
    const search = location.search;
    if (!search || handledSearch.current === search) return;
    const params = new URLSearchParams(search);
    const connected = params.get('steam');
    const errorCode = params.get('steam_error');
    if (!connected && !errorCode) return;
    handledSearch.current = search;
    if (connected === 'connected') {
      toast.success('Signed in through Steam', 'Your recent matches are one click away.');
      void refreshStatus();
    } else if (errorCode) {
      toast.error('Steam sign-in failed', STEAM_LOGIN_ERRORS[errorCode] ?? 'Steam sign-in failed. Try again.');
    }
    const target = id ? `/partidas/${encodeURIComponent(id)}` : '/partidas';
    navigate(target, { replace: true });
  }, [id, location.search, navigate, refreshStatus, toast]);

  const [query, setQuery] = useState('');
  const [modeFilter, setModeFilter] = useState<ModeFilter>('all');
  const [codeModalOpen, setCodeModalOpen] = useState(false);
  const [dragging, setDragging] = useState(false);
  const dragDepth = useRef(0);
  const uploadRef = useRef(upload);
  uploadRef.current = upload;
  const uploadingRef = useRef(uploading);
  uploadingRef.current = uploading;
  const fileRef = useRef<HTMLInputElement>(null);

  const matchDetail = useMatchDetail(id, refreshTick);

  // Drag and drop a demo file anywhere on the page.
  useEffect(() => {
    const hasFiles = (event: DragEvent) =>
      Array.from(event.dataTransfer?.types ?? []).includes('Files');
    const onEnter = (event: DragEvent) => {
      if (!hasFiles(event)) return;
      event.preventDefault();
      dragDepth.current += 1;
      if (!uploadingRef.current) setDragging(true);
    };
    const onOver = (event: DragEvent) => {
      if (!hasFiles(event)) return;
      event.preventDefault();
      if (event.dataTransfer) event.dataTransfer.dropEffect = 'copy';
    };
    const onLeave = (event: DragEvent) => {
      if (!hasFiles(event)) return;
      dragDepth.current = Math.max(0, dragDepth.current - 1);
      if (dragDepth.current === 0) setDragging(false);
    };
    const onDrop = (event: DragEvent) => {
      if (!hasFiles(event)) return;
      event.preventDefault();
      dragDepth.current = 0;
      setDragging(false);
      const file = event.dataTransfer?.files?.[0] ?? null;
      if (file && !uploadingRef.current) void uploadRef.current(file);
    };
    window.addEventListener('dragenter', onEnter);
    window.addEventListener('dragover', onOver);
    window.addEventListener('dragleave', onLeave);
    window.addEventListener('drop', onDrop);
    return () => {
      window.removeEventListener('dragenter', onEnter);
      window.removeEventListener('dragover', onOver);
      window.removeEventListener('dragleave', onLeave);
      window.removeEventListener('drop', onDrop);
    };
  }, []);

  const dropOverlay = dragging ? (
    <div className="drop-overlay" aria-hidden="true">
      <div className="drop-box">
        <UploadIcon size={30} />
        <b>Drop the demo to import</b>
        <span>.dem, .dem.gz, .dem.bz2 or .dem.zst</span>
      </div>
    </div>
  ) : null;
  const shareCodeModal = codeModalOpen ? <ShareCodeModal onClose={() => setCodeModalOpen(false)} /> : null;

  // /partidas (no id) => automatically selects the most recent match.
  useEffect(() => {
    if (id) return;
    if (!matchesLoaded || matches.length === 0) return;
    navigate(`/partidas/${encodeURIComponent(matches[0].id)}`, { replace: true });
  }, [id, matches, matchesLoaded, navigate]);

  const filtered = useMemo(() => {
    const q = normalizeText(query);
    return matches.filter((match) => {
      if (modeFilter !== 'all' && modeKey(match.mode) !== modeFilter) return false;
      if (!q) return true;
      const haystack = normalizeText(
        [match.map_name, match.map, prettyMapName(match.map), match.share_code, match.player_name, match.mode]
          .filter(Boolean)
          .join(' '),
      );
      return haystack.includes(q);
    });
  }, [matches, modeFilter, query]);

  const hasFilters = query.trim().length > 0 || modeFilter !== 'all';
  const clearFilters = () => {
    setQuery('');
    setModeFilter('all');
  };

  const handleFile = (file: File | null) => {
    if (file) void upload(file);
  };

  const steam = status?.steam;

  let syncedNode: ReactNode;
  if (!status) {
    syncedNode = <>checking Steam…</>;
  } else if (!syncConfiguredForAccount) {
    syncedNode = signedIn ? (
      <>
        Full history sync off · <Link to="/ajustes#sync">optional</Link>
      </>
    ) : (
      <>
        Steam sign-in optional · <Link to="/ajustes#sync">advanced sync</Link>
      </>
    );
  } else if (steam?.error) {
    syncedNode = <span className="synced-err">last sync failed</span>;
  } else if (steam?.last_sync_at) {
    syncedNode = <>synced {timeAgo(steam.last_sync_at)} · Valve Matchmaking</>;
  } else {
    syncedNode = <>connected · waiting for first sync</>;
  }
  const syncedOk = Boolean(status && syncConfiguredForAccount && !steam?.error && steam?.last_sync_at);

  const alertsNode = (
    <>
      {syncError ? (
        <div className="inline-alert bad matches-alert sync-stopped" role="alert">
          <AlertIcon size={15} />
          <span>
            <b>Full history sync stopped:</b> {syncError} Matches already found are kept.{' '}
            <Link to="/ajustes#sync">Check your sync codes</Link>
          </span>
        </div>
      ) : null}
      {recentError ? (
        <div className="inline-alert bad matches-alert" role="alert">
          <AlertIcon size={15} />
          <span>{recentError}</span>
          <button type="button" className="icon-btn matches-alert-x" onClick={clearRecentError} aria-label="Dismiss">
            <CloseIcon size={12} />
          </button>
        </div>
      ) : null}
    </>
  );

  // Optional second step after Steam sign-in: full match history sync (recent matches never depend on it).
  const syncOfferNode =
    signedIn && !syncConfiguredForAccount && !syncError ? (
      <div className="sync-offer">
        <span className="sync-offer-ic" aria-hidden="true">
          <SyncIcon size={15} />
        </span>
        <span className="sync-offer-txt">
          <b>Keep my full match history in sync</b>
          <span>
            Optional: add your match token, Authentication code and API key to import older matches too.{' '}
            <b>Find my recent matches</b> keeps working without it.
          </span>
        </span>
        <Link to="/ajustes#sync" className="btn sm sync-offer-btn">
          Set up sync
        </Link>
      </div>
    ) : null;

  const noticesNode =
    alertsNode || syncOfferNode ? (
      <div className="matches-notices">
        {alertsNode}
        {syncOfferNode}
      </div>
    ) : null;

  const topBar = (
    <div className="top">
      <h1>Matches</h1>
      <span className="count" title="Total matches">
        {matchesLoaded ? formatInt(matches.length) : '—'}
      </span>
      <span className={`synced${status && steam?.error && syncConfiguredForAccount ? ' bad' : ''}`}>{syncedOk ? <CheckIcon size={12} /> : <ClockIcon size={12} />}{syncedNode}</span>
      <div className="grow" />
      <div className="search">
        <SearchIcon />
        <input
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Search map, share code…"
          aria-label="Search matches by map or share code"
          spellCheck={false}
          autoComplete="off"
        />
        {query ? (
          <button type="button" className="search-clear" onClick={() => setQuery('')} aria-label="Clear search">
            <CloseIcon size={12} />
          </button>
        ) : null}
      </div>
      {signedIn ? (
        <button
          type="button"
          className="btn sm primary find-btn"
          onClick={() => void findRecent()}
          disabled={finding}
          title="Read your recent Valve matches from the Steam client (Steam running, CS2 closed). No demo is downloaded until you choose one."
        >
          {finding ? <Spinner size={13} /> : <SearchIcon size={14} />}
          {finding ? 'Finding…' : 'Find my recent matches'}
        </button>
      ) : null}
      <button
        type="button"
        className="btn sm upload-btn"
        onClick={() => setCodeModalOpen(true)}
        title="Add a match by its CS2 share code (Watch → Your Matches)"
      >
        <PlayIcon size={13} />
        Paste share code
      </button>
      <button
        type="button"
        className="btn sm upload-btn"
        onClick={() => void importFromCs2()}
        disabled={importing}
        title="Import the demos CS2 downloaded (Watch → Your Matches → Download)"
      >
        {importing ? <Spinner size={13} /> : <FolderIcon size={14} />}
        {importing ? 'Importing…' : 'Import from CS2'}
      </button>
      <button
        type="button"
        className="btn sm upload-btn"
        onClick={() => fileRef.current?.click()}
        disabled={uploading}
        title="Upload a .dem, .dem.gz, .dem.bz2 or .dem.zst file"
      >
        {uploading ? <Spinner size={13} /> : <UploadIcon size={14} />}
        {uploading ? 'Uploading…' : 'Upload demo'}
      </button>
      <input
        ref={fileRef}
        type="file"
        accept=".dem,.gz,.bz2,.zst"
        hidden
        onChange={(event) => {
          const file = event.target.files?.[0] ?? null;
          event.target.value = '';
          handleFile(file);
        }}
      />
    </div>
  );

  // ---- list loading / error states ----
  if (!matchesLoaded && matchesError) {
    return (
      <div className="matches-page">
        {topBar}
        {noticesNode}
        <div className="content content-single">
          <div className="feedback-panel" role="alert">
            <div className="feedback-ic bad">
              <CalendarIcon size={24} />
            </div>
            <h2>Could not load matches</h2>
            <p>{matchesError}</p>
            <button type="button" className="btn primary feedback-btn" onClick={() => void refreshMatches()}>
              Try again
            </button>
          </div>
        </div>
        {dropOverlay}
      </div>
    );
  }

  if (!matchesLoaded) {
    return (
      <div className="matches-page">
        {topBar}
        {noticesNode}
        <div className="content content-single">
          <div className="boot-inline">
            <Spinner size={22} label="Loading matches" />
            <span>Loading matches…</span>
          </div>
        </div>
      </div>
    );
  }

  // ---- empty state (no matches) ----
  if (matches.length === 0) {
    const secondaryActions = (
      <>
        <button type="button" className="btn lg" onClick={() => void importFromCs2()} disabled={importing}>
          {importing ? <Spinner size={14} /> : <FolderIcon size={15} />}
          {importing ? 'Importing from CS2…' : 'Import from CS2'}
        </button>
        <button
          type="button"
          className="btn lg"
          onClick={() => fileRef.current?.click()}
          disabled={uploading}
        >
          {uploading ? <Spinner size={14} /> : <UploadIcon size={15} />}
          {uploading ? 'Uploading demo…' : 'Upload .dem file'}
        </button>
        <button type="button" className="btn lg" onClick={() => setCodeModalOpen(true)}>
          <PlayIcon size={15} />
          Paste share code
        </button>
      </>
    );
    return (
      <div className="matches-page">
        {topBar}
        {noticesNode}
        <div className="content content-single">
          {signedIn && user ? (
            <div className="empty-hero">
              <div className="empty-ic">
                <SearchIcon size={28} />
              </div>
              <h2>Find your recent matches</h2>
              <p>
                Read your latest Valve Matchmaking matches from the Steam client on this PC — no API key, no share code.
                FragClip only lists them; a demo is downloaded when you click <b>Download demo</b> on a match.
              </p>
              <div className="empty-actions">
                <button type="button" className="btn primary lg" onClick={() => void findRecent()} disabled={finding}>
                  {finding ? <Spinner size={14} /> : <SearchIcon size={15} />}
                  {finding ? 'Finding your matches…' : 'Find my recent matches'}
                </button>
              </div>
              <p className="hint signin-note">
                Keep <b>Steam running</b> and <b>CS2 closed</b>. You are signed in as{' '}
                <b>{user.name?.trim() || 'Steam player'}</b>.
              </p>
              <div className="empty-divider">
                <span>or bring a demo yourself</span>
              </div>
              <div className="empty-actions">{secondaryActions}</div>
              <p className="hint">
                <b>Import from CS2</b>: download the demo in-game under <b>Watch → Your Matches → Download</b> and FragClip
                imports it from the <code>replays</code> folder. <b>Paste share code</b>: adds the match by its{' '}
                <code>CSGO-…</code> code; then click <b>Download demo</b> with Steam running and CS2 closed.
              </p>
              <p className="hint signin-note">
                Sign-in happens on Steam's own page; FragClip never sees your password and only gets your public SteamID.
              </p>
            </div>
          ) : (
            <div className="empty-hero">
              <div className="empty-ic">
                <ClapperIcon size={30} />
              </div>
              <h2>Your recent matches, right here</h2>
              <p>
                Sign in through Steam to list your recent Valve Matchmaking matches and pick which demos to download —
                no API key or share code needed. Everything else keeps working without signing in.
              </p>
              <div className="empty-actions">
                <a
                  className="btn primary lg"
                  href="/api/steam/login"
                  title="Sign in on Steam's own page — FragClip never sees your password"
                >
                  Sign in through Steam
                </a>
              </div>
              <p className="hint signin-note">
                Sign-in happens on Steam's own page; FragClip never sees your password and only gets your public SteamID.
              </p>
              <div className="empty-divider">
                <span>or bring a demo yourself</span>
              </div>
              <div className="empty-actions">{secondaryActions}</div>
              <p className="hint">
                <b>Import from CS2</b>: download the demo in-game under <b>Watch → Your Matches → Download</b> and FragClip
                imports it from the <code>replays</code> folder. <b>Paste share code</b>: adds the match by its{' '}
                <code>CSGO-…</code> code; then click <b>Download demo</b> with Steam running and CS2 closed.
              </p>
              <p className="hint">
                Steam sign-in is optional; FragClip never sees your password. Automatic match-history sync with an API
                key lives in <Link to="/ajustes#advanced">Settings → Advanced</Link>.
              </p>
            </div>
          )}
        </div>
        {dropOverlay}
        {shareCodeModal}
      </div>
    );
  }

  // ---- detail (right column) ----
  let detailNode: ReactNode;
  if (matchDetail.detail) {
    detailNode = (
      <MatchDetailPanel key={matchDetail.detail.id} detail={matchDetail.detail} onReload={matchDetail.reload} />
    );
  } else if (matchDetail.error) {
    const err = matchDetail.error;
    const notFound = err.status === 404;
    detailNode = (
      <div className="detail detail-placeholder">
        <div className="feedback-panel compact" role="alert">
          <div className="feedback-ic bad">
            <CalendarIcon size={22} />
          </div>
          <h2>{notFound ? 'Match not found' : 'Could not load the match'}</h2>
          <p>
            {notFound
              ? 'This match is no longer in the local list. Pick another match next to it.'
              : err.detail}
          </p>
          <div className="feedback-actions">
            {!notFound ? (
              <button type="button" className="btn" onClick={matchDetail.reload}>
                Try again
              </button>
            ) : (
              <button
                type="button"
                className="btn primary"
                onClick={() => navigate(`/partidas/${encodeURIComponent(matches[0].id)}`)}
              >
                View latest match
              </button>
            )}
          </div>
        </div>
      </div>
    );
  } else {
    detailNode = (
      <div className="detail detail-placeholder">
        {id ? (
          <Spinner size={24} label="Loading match" />
        ) : (
          <div className="state-panel">
            <div className="state-ic">
              <CalendarIcon size={24} />
            </div>
            <h3>Select a match</h3>
            <p>Pick a match from the list to see the moments, the stats and generate highlights.</p>
          </div>
        )}
      </div>
    );
  }

  return (
    <div className="matches-page">
      {topBar}
      {noticesNode}
      <div className="content">
        <div className="list">
          <div className="listhead">
            <span>
              Recent · {formatInt(filtered.length)} of {formatInt(matches.length)}
            </span>
            <div className="filters" role="group" aria-label="Filter by mode">
              {MODE_FILTERS.map((filter) => (
                <button
                  key={filter.key}
                  type="button"
                  className={`chip${modeFilter === filter.key ? ' on' : ''}`}
                  aria-pressed={modeFilter === filter.key}
                  onClick={() => setModeFilter(filter.key)}
                >
                  {filter.label}
                </button>
              ))}
            </div>
          </div>
          <div className="list-scroll">
            {filtered.length === 0 ? (
              <div className="list-empty">
                <p>
                  No matches found
                  {query.trim() ? (
                    <>
                      {' '}
                      for <b>“{query.trim()}”</b>
                    </>
                  ) : null}
                  .
                </p>
                <button type="button" className="btn sm" onClick={clearFilters}>
                  Clear filters
                </button>
              </div>
            ) : (
              filtered.map((match) => <MatchCard key={match.id} match={match} selected={match.id === id} />)
            )}
          </div>
          {hasFilters && filtered.length > 0 ? (
            <div className="list-foot">
              <span>
                Showing {formatInt(filtered.length)} of {formatInt(matches.length)} matches
              </span>
              <button type="button" className="link-btn" onClick={clearFilters}>
                Clear filters
              </button>
            </div>
          ) : null}
        </div>

        {detailNode}
      </div>
      {dropOverlay}
      {shareCodeModal}
    </div>
  );
}
