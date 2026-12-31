import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { Spinner } from '../components/Feedback';
import {
  CalendarIcon,
  CheckIcon,
  ClapperIcon,
  ClockIcon,
  CloseIcon,
  FolderIcon,
  PlayIcon,
  SearchIcon,
  UploadIcon,
} from '../components/Icons';
import { MapThumb } from '../components/MapArt';
import { StatusPill } from '../components/StatusPill';
import { useApp } from '../context/AppContext';
import { useCs2Import } from '../hooks/useCs2Import';
import { useMatchDetail } from '../hooks/useMatchDetail';
import { useSteamSync } from '../hooks/useSteamSync';
import { useUploadDemo } from '../hooks/useUploadDemo';
import type { MatchSummary } from '../types';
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
  const {
    status,
    matches,
    matchesLoaded,
    matchesError,
    refreshMatches,
    refreshTick,
  } = useApp();
  const { uploading, upload } = useUploadDemo();
  const { syncing, sync } = useSteamSync();
  const { importing, importFromCs2 } = useCs2Import();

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
  const steamConfigured = Boolean(steam?.configured);

  let syncedNode: ReactNode;
  if (!status) {
    syncedNode = <>checking Steam…</>;
  } else if (!steam?.configured) {
    syncedNode = (
      <>
        Steam optional · <Link to="/ajustes">set up</Link>
      </>
    );
  } else if (steam.error) {
    syncedNode = <span className="synced-err">last sync failed</span>;
  } else if (steam.last_sync_at) {
    syncedNode = <>synced {timeAgo(steam.last_sync_at)} · Valve Matchmaking</>;
  } else {
    syncedNode = <>connected · waiting for first sync</>;
  }
  const syncedOk = Boolean(status && steam?.configured && !steam.error && steam.last_sync_at);

  const topBar = (
    <div className="top">
      <h1>Matches</h1>
      <span className="count" title="Total matches">
        {matchesLoaded ? formatInt(matches.length) : '—'}
      </span>
      <span className={`synced${status && steam?.configured && steam.error ? ' bad' : ''}`}>{syncedOk ? <CheckIcon size={12} /> : <ClockIcon size={12} />}{syncedNode}</span>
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
    return (
      <div className="matches-page">
        {topBar}
        <div className="content content-single">
          <div className="empty-hero">
            <div className="empty-ic">
              <ClapperIcon size={30} />
            </div>
            <h2>Start with a demo</h2>
            <p>
              Drag a <code>.dem</code> file anywhere on this screen, import the demos you downloaded
              in CS2 or paste a <b>share code</b>. <b>No Steam login or credentials needed.</b>
            </p>
            <div className="empty-actions">
              <button
                type="button"
                className="btn primary lg"
                onClick={() => void importFromCs2()}
                disabled={importing}
              >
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
            </div>
            <p className="hint">
              <b>Import from CS2</b>: download the demo in-game under <b>Watch → Your Matches → Download</b> and FragClip
              imports it from the <code>replays</code> folder. <b>Paste share code</b>: adds the match by its
              <code>CSGO-…</code> code; then click <b>Download demo</b> with Steam running and CS2 closed.
            </p>
            <p className="hint">
              {steamConfigured ? (
                <>
                  Want automatic sync for your matches?{' '}
                  <button type="button" className="link-btn" onClick={() => void sync()} disabled={syncing}>
                    {syncing ? 'Syncing…' : 'Sync Steam'}
                  </button>
                </>
              ) : (
                <>
                  Automatic match sync through Steam is <Link to="/ajustes">optional</Link> — set it up in
                  Settings if you want.
                </>
              )}
            </p>
          </div>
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
