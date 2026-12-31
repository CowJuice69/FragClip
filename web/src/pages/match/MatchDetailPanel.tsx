import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react';
import { api, buildEdlUrl, toApiError, type RenderPayload } from '../../api';
import { Spinner } from '../../components/Feedback';
import {
  AlertIcon,
  ChevronDownIcon,
  DownloadIcon,
  InfoIcon,
  PlayIcon,
  RotateIcon,
  ScanIcon,
  UploadIcon,
} from '../../components/Icons';
import { JobProgress, JobQueueCard } from '../../components/JobParts';
import { MapHeroBg, MapIcon } from '../../components/MapArt';
import { useApp } from '../../context/AppContext';
import { useToast } from '../../context/ToastContext';
import { useUploadDemo } from '../../hooks/useUploadDemo';
import type { MatchDetail } from '../../types';
import {
  featuredNameForDetail,
  formatAdr,
  formatCompactDateTime,
  formatInt,
  formatNumber,
  formatScore,
  isActiveJob,
  matchTitle,
  modeLabel,
  sortByRank,
} from '../../utils/format';
import { DemoUrlModal } from './DemoUrlModal';
import { FilesTab } from './FilesTab';
import { HighlightsTab } from './HighlightsTab';
import { RoundsTab } from './RoundsTab';
import { StatsTab } from './StatsTab';

type TabKey = 'highlights' | 'stats' | 'rounds' | 'files';

const TABS: { key: TabKey; label: string }[] = [
  { key: 'highlights', label: 'Highlights' },
  { key: 'stats', label: 'Stats' },
  { key: 'rounds', label: 'Round timeline' },
  { key: 'files', label: 'Files' },
];

interface MatchDetailPanelProps {
  detail: MatchDetail;
  onReload: () => void;
}

interface UrlModalState {
  message: string | null;
}

export function MatchDetailPanel({ detail, onReload }: MatchDetailPanelProps) {
  const {
    jobs,
    runningJob,
    queuedCount,
    settings,
    presets,
    resolutions,
    trackJobs,
    refreshJobs,
    refreshMatches,
    refreshStatus,
  } = useApp();
  const toast = useToast();
  const { uploading, upload } = useUploadDemo();

  const [tab, setTab] = useState<TabKey>('highlights');
  const [urlModal, setUrlModal] = useState<UrlModalState | null>(null);
  const [downloading, setDownloading] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [rendering, setRendering] = useState(false);
  const [presetChoice, setPresetChoice] = useState<string | null>(null);
  const [resolutionChoice, setResolutionChoice] = useState<string | null>(null);

  const moments = useMemo(() => sortByRank(detail.moments), [detail.moments]);
  const rounds = useMemo(
    () => [...(detail.rounds ?? [])].sort((a, b) => a.index - b.index),
    [detail.rounds],
  );
  const momentsKey = useMemo(() => moments.map((m) => `${m.id}@${m.rank}`).join('|'), [moments]);

  const topN = useMemo(() => {
    const raw = settings?.top_n ?? 5;
    if (!Number.isFinite(raw)) return 5;
    return Math.min(10, Math.max(1, Math.round(raw)));
  }, [settings?.top_n]);

  const topIds = useMemo(() => moments.slice(0, topN).map((m) => m.id), [moments, topN]);

  // ---- moment selection (automatic top N + individual overrides) ----
  const [auto, setAuto] = useState(true);
  const [selected, setSelected] = useState<Set<string>>(() => new Set(topIds));
  const [focusMomentId, setFocusMomentId] = useState<string | null>(null);

  // Re-analysis (moment set changed) => go back to automatic mode.
  useEffect(() => {
    setAuto(true);
  }, [momentsKey]);

  // Automatic mode => selection = top N by rank (topIds is derived from momentsKey + topN).
  useEffect(() => {
    if (auto) setSelected(new Set(topIds));
  }, [auto, momentsKey, topN]);

  const selectedIds = useMemo(
    () => moments.filter((m) => selected.has(m.id)).map((m) => m.id),
    [moments, selected],
  );
  const selectedCount = selectedIds.length;

  const toggleMoment = useCallback((momentId: string) => {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(momentId)) next.delete(momentId);
      else next.add(momentId);
      return next;
    });
  }, []);

  const handlePickRound = useCallback(
    (roundIndex: number) => {
      const moment = moments.find((m) => m.round === roundIndex);
      if (!moment) return;
      setSelected((prev) => {
        if (prev.has(moment.id)) return prev;
        const next = new Set(prev);
        next.add(moment.id);
        return next;
      });
      setFocusMomentId(moment.id);
    },
    [moments],
  );

  const handleOpenMoment = useCallback((momentId: string) => {
    setSelected((prev) => {
      if (prev.has(momentId)) return prev;
      const next = new Set(prev);
      next.add(momentId);
      return next;
    });
    setTab('highlights');
    setFocusMomentId(momentId);
  }, []);

  const handleFocusHandled = useCallback(() => setFocusMomentId(null), []);

  // ---- preset / resolution ----
  const presetValue = useMemo(() => {
    const ids = presets.map((p) => p.id);
    if (presetChoice && ids.includes(presetChoice)) return presetChoice;
    const fallback = settings?.default_preset;
    if (fallback && ids.includes(fallback)) return fallback;
    return ids[0] ?? 'clean';
  }, [presetChoice, presets, settings?.default_preset]);

  const resolutionValue = useMemo(() => {
    const ids = resolutions.map((r) => r.id);
    if (resolutionChoice && ids.includes(resolutionChoice)) return resolutionChoice;
    const fallback = settings?.default_resolution;
    if (fallback && ids.includes(fallback)) return fallback;
    return ids[0] ?? '1080p60';
  }, [resolutionChoice, resolutions, settings?.default_resolution]);

  const presetName = presets.find((p) => p.id === presetValue)?.name ?? presetValue;
  const resolutionLabel = resolutions.find((r) => r.id === resolutionValue)?.label ?? resolutionValue;

  // ---- active jobs for this match ----
  const activeForMatch = useMemo(
    () => jobs.filter((job) => job.match_id === detail.id && isActiveJob(job)),
    [jobs, detail.id],
  );
  const downloadJob = activeForMatch.find((job) => job.type === 'download') ?? null;
  const analyzeJob = activeForMatch.find((job) => job.type === 'analyze') ?? null;

  // ---- actions ----
  const startDownload = useCallback(async () => {
    if (downloading) return;
    setDownloading(true);
    try {
      const result = await api.downloadDemo(detail.id);
      if (result.job) {
        trackJobs([result.job]);
        toast.success('Downloading demo', result.job.title || 'Download started');
        await refreshJobs();
      } else {
        toast.info(result.message ?? 'Demo is already available');
        onReload();
        void refreshMatches();
        void refreshStatus();
      }
    } catch (error) {
      const err = toApiError(error);
      if (err.status >= 400 && err.status < 500) {
        // 422 (needs_url) or any 4xx => ask for a direct URL / upload
        setUrlModal({ message: err.detail });
      } else {
        toast.error('Could not download the demo', err.detail);
      }
    } finally {
      setDownloading(false);
    }
  }, [detail.id, downloading, onReload, refreshJobs, refreshMatches, refreshStatus, toast, trackJobs]);

  const submitDownloadUrl = useCallback(
    async (url: string): Promise<boolean> => {
      if (downloading) return false;
      setDownloading(true);
      try {
        const result = await api.downloadDemo(detail.id, url);
        if (result.job) {
          trackJobs([result.job]);
          toast.success('Downloading demo', result.job.title || 'Download started');
          await refreshJobs();
        } else {
          toast.info(result.message ?? 'Demo is already available');
          onReload();
          void refreshMatches();
          void refreshStatus();
        }
        setUrlModal(null);
        return true;
      } catch (error) {
        const err = toApiError(error);
        if (err.status >= 400 && err.status < 500) {
          // Stays in the modal, showing the updated backend message.
          setUrlModal({ message: err.detail });
        } else {
          toast.error('Could not download the demo', err.detail);
        }
        return false;
      } finally {
        setDownloading(false);
      }
    },
    [detail.id, downloading, onReload, refreshJobs, refreshMatches, refreshStatus, toast, trackJobs],
  );

  const uploadFromModal = useCallback(
    async (file: File): Promise<boolean> => {
      const ok = await upload(file);
      if (ok) setUrlModal(null);
      return ok;
    },
    [upload],
  );

  const startAnalyze = useCallback(async () => {
    if (analyzing) return;
    setAnalyzing(true);
    try {
      const result = await api.analyzeMatch(detail.id);
      trackJobs([result.job]);
      toast.success('Analysis started', result.job?.title || 'The demo will be analyzed shortly');
      await refreshJobs();
      onReload();
    } catch (error) {
      const err = toApiError(error);
      toast.error('Could not analyze the demo', err.detail);
      void refreshJobs();
      onReload();
    } finally {
      setAnalyzing(false);
    }
  }, [analyzing, detail.id, onReload, refreshJobs, toast, trackJobs]);

  const handleRender = useCallback(async () => {
    if (rendering || selectedCount === 0) return;
    setRendering(true);
    try {
      const payload: RenderPayload = {
        moment_ids: selectedIds,
        preset: presetValue,
        resolution: resolutionValue,
      };
      const result = await api.renderHighlights(detail.id, payload);
      const newJobs = Array.isArray(result.jobs) ? result.jobs : [];
      trackJobs(newJobs);
      const count = newJobs.length || selectedCount;
      toast.success(
        `${formatInt(count)} ${count === 1 ? 'highlight' : 'highlights'} queued`,
        `${presetName} · ${resolutionLabel}`,
      );
      await refreshJobs();
    } catch (error) {
      const err = toApiError(error);
      toast.error('Could not generate the highlights', err.detail);
      void refreshJobs();
      onReload();
    } finally {
      setRendering(false);
    }
  }, [
    detail.id,
    onReload,
    presetName,
    presetValue,
    refreshJobs,
    rendering,
    resolutionLabel,
    resolutionValue,
    selectedCount,
    selectedIds,
    toast,
    trackJobs,
  ]);

  // ---- display-derived data ----
  const title = matchTitle(detail);
  const hasScore = detail.score_us !== null && detail.score_us !== undefined && detail.score_them !== null && detail.score_them !== undefined;
  const score = formatScore(detail.score_us, detail.score_them);
  const resultClass = detail.result === 'win' ? 'win' : detail.result === 'loss' ? 'loss' : 'tie';
  const pov = featuredNameForDetail(detail);
  const isError = detail.status === 'error';
  const hasDemo = Boolean(detail.has_demo);
  const analyzed = moments.length > 0;
  const edlHref = buildEdlUrl(detail.id, presetValue, selectedIds);

  const metaParts: string[] = [];
  if (detail.mode) metaParts.push(modeLabel(detail.mode));
  const compactDate = formatCompactDateTime(detail.played_at);
  if (compactDate) metaParts.push(compactDate);
  if (detail.kills !== null || detail.deaths !== null || detail.assists !== null) {
    metaParts.push(
      `${formatNumber(detail.kills, '0')}/${formatNumber(detail.deaths, '0')}/${formatNumber(detail.assists, '0')}`,
    );
  }
  if (detail.adr !== null && detail.adr !== undefined) metaParts.push(`ADR ${formatAdr(detail.adr)}`);

  // ---- content according to the match state ----
  const wrapState = (node: ReactNode) => <div className="tab-scroll state-scroll">{node}</div>;

  let body: ReactNode;
  if (isError) {
    const activeJob = analyzeJob ?? downloadJob;
    body = wrapState(
      <div className="state-panel" role="alert">
        <div className="state-ic bad">
          <AlertIcon size={24} />
        </div>
        <h3>Error processing this match</h3>
        <p className="state-msg">
          {detail.error?.trim() || 'An error occurred while processing this match. Try again.'}
        </p>
        {activeJob ? (
          <div className="state-job">
            <JobProgress job={activeJob} />
          </div>
        ) : (
          <div className="state-actions">
            {hasDemo ? (
              <button type="button" className="btn primary lg" onClick={() => void startAnalyze()} disabled={analyzing}>
                {analyzing ? <Spinner size={15} /> : <RotateIcon size={16} />}
                {analyzing ? 'Starting…' : 'Re-analyze demo'}
              </button>
            ) : (
              <>
                <button type="button" className="btn primary lg" onClick={() => void startDownload()} disabled={downloading}>
                  {downloading ? <Spinner size={15} /> : <DownloadIcon size={16} />}
                  {downloading ? 'Starting download…' : 'Download demo'}
                </button>
                <button type="button" className="btn ghost lg" onClick={() => setUrlModal({ message: null })}>
                  <UploadIcon size={15} />
                  Enter URL or upload file
                </button>
              </>
            )}
          </div>
        )}
      </div>,
    );
  } else if (!hasDemo) {
    body = wrapState(
      <div className="state-panel">
        <div className={`state-ic ${detail.status === 'expired' ? 'muted' : 'warn'}`}>
          {downloadJob ? <Spinner size={22} /> : <DownloadIcon size={24} />}
        </div>
        <h3>Demo not downloaded yet</h3>
        <p>
          Click <b>Download demo</b> with Steam running and CS2 closed: FragClip resolves the link through the Game
          Coordinator. You can also download it in CS2 (Watch → Your Matches → Download) and use{' '}
          <b>Import from CS2</b>, or enter a URL / upload the <code>.dem</code> file.
        </p>
        {detail.status === 'expired' ? (
          <p className="state-warn">
            <InfoIcon size={15} />
            <span>
              This demo link has expired — Valve keeps links for about 1 month. Paste a direct URL or upload the
              .dem file to continue.
            </span>
          </p>
        ) : (
          <p className="state-hint">
            <InfoIcon size={15} />
            <span>The Valve download link expires about 1 month after the match.</span>
          </p>
        )}
        {downloadJob ? (
          <div className="state-job">
            <JobProgress job={downloadJob} verb="Downloading" />
          </div>
        ) : (
          <div className="state-actions">
            <button type="button" className="btn primary lg" onClick={() => void startDownload()} disabled={downloading}>
              {downloading ? <Spinner size={15} /> : <DownloadIcon size={16} />}
              {downloading ? 'Starting download…' : 'Download demo'}
            </button>
            <button type="button" className="btn ghost lg" onClick={() => setUrlModal({ message: null })}>
              <UploadIcon size={15} />
              I have the URL or file
            </button>
          </div>
        )}
      </div>,
    );
  } else if (!analyzed) {
    body = wrapState(
      <div className="state-panel">
        <div className="state-ic ok">
          {analyzeJob ? <Spinner size={22} /> : <ScanIcon size={24} />}
        </div>
        <h3>Demo ready to analyze</h3>
        <p>
          The demo is on the server. Analyze it to detect the best moments and build the round timeline and
          player stats.
        </p>
        {analyzeJob ? (
          <div className="state-job">
            <JobProgress job={analyzeJob} verb="Analyzing" />
          </div>
        ) : (
          <div className="state-actions">
            <button type="button" className="btn primary lg" onClick={() => void startAnalyze()} disabled={analyzing}>
              {analyzing ? <Spinner size={15} /> : <ScanIcon size={16} />}
              {analyzing ? 'Starting analysis…' : 'Analyze demo'}
            </button>
          </div>
        )}
      </div>,
    );
  } else if (tab === 'highlights') {
    body = (
      <HighlightsTab
        moments={moments}
        rounds={rounds}
        topN={topN}
        auto={auto}
        onToggleAuto={() => setAuto((prev) => !prev)}
        selected={selected}
        onToggleMoment={toggleMoment}
        onPickRound={handlePickRound}
        pov={pov}
        focusMomentId={focusMomentId}
        onFocusHandled={handleFocusHandled}
      />
    );
  } else {
    let panel: ReactNode;
    if (tab === 'stats') {
      panel = <StatsTab teams={detail.teams} />;
    } else if (tab === 'rounds') {
      panel = <RoundsTab rounds={rounds} moments={moments} onOpenMoment={handleOpenMoment} />;
    } else {
      panel = (
        <FilesTab
          demo={detail.demo}
          status={detail.status}
          edlHref={edlHref}
          onAnalyze={() => void startAnalyze()}
          analyzing={analyzing}
        />
      );
    }
    body = <div className="tab-scroll">{panel}</div>;
  }

  const canRender = analyzed && selectedCount > 0 && !rendering;

  return (
    <section className="detail" aria-label={`Match details ${title}`}>
      <div className="hero">
        <MapHeroBg mapKey={detail.map} mapName={title} />
        <div className="fade" />
        <div className="hero-in">
          <div className="drow">
            <MapIcon mapKey={detail.map} mapName={title} />
            <span className="big" title={title}>
              {title}
            </span>
            {hasScore ? (
              <span
                className={`sc ${resultClass}`}
                title={detail.result === 'win' ? 'Win' : detail.result === 'loss' ? 'Loss' : 'Score'}
              >
                {score}
              </span>
            ) : null}
            {metaParts.length > 0 ? (
              <span className="meta" title={metaParts.join(' · ')}>
                {metaParts.join(' · ')}
              </span>
            ) : null}
          </div>
          <div className="tabs" role="tablist" aria-label="Match sections">
            {TABS.map((item) => (
              <button
                key={item.key}
                type="button"
                role="tab"
                aria-selected={tab === item.key}
                className={tab === item.key ? 'on' : undefined}
                onClick={() => setTab(item.key)}
              >
                {item.label}
              </button>
            ))}
          </div>
        </div>
      </div>

      <div className="dbody">
        {body}
        <JobQueueCard running={runningJob} queued={queuedCount} />
      </div>

      <div className="actions">
        <button type="button" className="btn primary gen" onClick={() => void handleRender()} disabled={!canRender}>
          {rendering ? <Spinner size={15} /> : <PlayIcon size={16} />}
          Generate {formatInt(selectedCount)} {selectedCount === 1 ? 'highlight' : 'highlights'}
        </button>

        <label className="sel" title="Effect preset applied to the render">
          <span>Effects</span>
          <select
            className="nsel"
            value={presetValue}
            onChange={(event) => setPresetChoice(event.target.value)}
            aria-label="Effects"
          >
            {presets.length === 0 ? (
              <option value={presetValue}>{presetName}</option>
            ) : (
              presets.map((preset) => (
                <option key={preset.id} value={preset.id}>
                  {preset.name}
                </option>
              ))
            )}
          </select>
          <ChevronDownIcon />
        </label>

        <label className="sel" title="Resolution and FPS of the clip">
          <span>Output</span>
          <select
            className="nsel"
            value={resolutionValue}
            onChange={(event) => setResolutionChoice(event.target.value)}
            aria-label="Output"
          >
            {resolutions.length === 0 ? (
              <option value={resolutionValue}>{resolutionLabel}</option>
            ) : (
              resolutions.map((resolution) => (
                <option key={resolution.id} value={resolution.id}>
                  {resolution.label}
                </option>
              ))
            )}
          </select>
          <ChevronDownIcon />
        </label>

        <div className="sel sel-static" title={pov !== '—' ? `POV: ${pov}` : 'Featured player POV'}>
          <span>POV</span>
          <b>{pov}</b>
        </div>

        <div className="grow" />

        {analyzed ? (
          <a
            className="btn ghost"
            href={edlHref}
            download
            title="Download the EDL (JSON) of the selected moments"
          >
            Export EDL
          </a>
        ) : (
          <button type="button" className="btn ghost" disabled title="Available after the demo is analyzed">
            Export EDL
          </button>
        )}
      </div>

      {urlModal ? (
        <DemoUrlModal
          matchName={title}
          message={urlModal.message}
          submitting={downloading}
          uploading={uploading}
          onClose={() => setUrlModal(null)}
          onSubmitUrl={submitDownloadUrl}
          onUploadFile={uploadFromModal}
        />
      ) : null}
    </section>
  );
}
