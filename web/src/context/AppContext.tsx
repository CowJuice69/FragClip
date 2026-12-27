import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import { api, toApiError } from '../api';
import type {
  Clip,
  Job,
  JobsResponse,
  MatchSummary,
  Preset,
  Resolution,
  Settings,
  Status,
} from '../types';
import { isActiveJob, jobDoneTitle, jobTypeLabel } from '../utils/format';
import { useToast } from './ToastContext';

export type BootState = 'loading' | 'ready' | 'error';

interface AppContextValue {
  bootState: BootState;
  bootError: string | null;
  retryBoot: () => void;
  connectionLost: boolean;

  status: Status | null;
  matches: MatchSummary[];
  matchesLoaded: boolean;
  matchesError: string | null;
  clips: Clip[];
  clipsLoaded: boolean;
  jobs: Job[];
  runningJob: Job | null;
  queuedCount: number;
  activeJobsCount: number;
  presets: Preset[];
  resolutions: Resolution[];
  presetsLoaded: boolean;
  settings: Settings | null;

  /** Incrementa sempre que um job ativo termina (sucesso ou erro). */
  refreshTick: number;

  refreshAll: () => Promise<void>;
  refreshStatus: () => Promise<Status | null>;
  refreshMatches: () => Promise<void>;
  refreshLibrary: () => Promise<void>;
  refreshJobs: () => Promise<JobsResponse | null>;
  refreshSettings: () => Promise<void>;
  applySettings: (settings: Settings) => void;
  trackJobs: (newJobs: Job[]) => void;
}

const AppContext = createContext<AppContextValue | null>(null);

export function useApp(): AppContextValue {
  const ctx = useContext(AppContext);
  if (!ctx) throw new Error('useApp precisa estar dentro de <AppProvider>.');
  return ctx;
}

const ACTIVE_POLL_MS = 1200;
const IDLE_POLL_MS = 4000;
const OFFLINE_TEXT =
  'Verifique se o backend do FragClip está rodando em http://127.0.0.1:8765 e tente novamente.';

export function AppProvider({ children }: { children: ReactNode }) {
  const toast = useToast();

  const [bootState, setBootState] = useState<BootState>('loading');
  const [bootError, setBootError] = useState<string | null>(null);
  const [connectionLost, setConnectionLost] = useState(false);

  const [status, setStatus] = useState<Status | null>(null);
  const [matches, setMatches] = useState<MatchSummary[]>([]);
  const [matchesLoaded, setMatchesLoaded] = useState(false);
  const [matchesError, setMatchesError] = useState<string | null>(null);
  const [clips, setClips] = useState<Clip[]>([]);
  const [clipsLoaded, setClipsLoaded] = useState(false);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [runningJob, setRunningJob] = useState<Job | null>(null);
  const [queuedCount, setQueuedCount] = useState(0);
  const [presets, setPresets] = useState<Preset[]>([]);
  const [resolutions, setResolutions] = useState<Resolution[]>([]);
  const [presetsLoaded, setPresetsLoaded] = useState(false);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [refreshTick, setRefreshTick] = useState(0);

  /** Jobs ativos observados no último poll (para detectar conclusões). */
  const activeRef = useRef<Map<number, Job>>(new Map());

  const markOnline = useCallback(() => {
    setConnectionLost((prev) => (prev ? false : prev));
  }, []);

  const markOfflineIfNetwork = useCallback((error: unknown) => {
    if (toApiError(error).isNetwork) {
      setConnectionLost((prev) => (prev ? prev : true));
    }
  }, []);

  // ---------------------------------------------------------------- fetchers

  const refreshStatus = useCallback(async (): Promise<Status | null> => {
    try {
      const data = await api.getStatus();
      setStatus(data);
      markOnline();
      return data;
    } catch (error) {
      markOfflineIfNetwork(error);
      return null;
    }
  }, [markOnline, markOfflineIfNetwork]);

  const refreshMatches = useCallback(async (): Promise<void> => {
    try {
      const list = await api.getMatches();
      setMatches(list);
      setMatchesLoaded(true);
      setMatchesError(null);
      markOnline();
    } catch (error) {
      const err = toApiError(error);
      setMatchesError(err.detail);
      markOfflineIfNetwork(err);
    }
  }, [markOnline, markOfflineIfNetwork]);

  const refreshLibrary = useCallback(async (): Promise<void> => {
    try {
      const list = await api.getLibrary();
      setClips(list);
      setClipsLoaded(true);
      markOnline();
    } catch (error) {
      markOfflineIfNetwork(error);
    }
  }, [markOnline, markOfflineIfNetwork]);

  const refreshSettings = useCallback(async (): Promise<void> => {
    const [presetsResult, settingsResult] = await Promise.allSettled([api.getPresets(), api.getSettings()]);
    if (presetsResult.status === 'fulfilled') {
      setPresets(presetsResult.value.presets);
      setResolutions(presetsResult.value.resolutions);
      setPresetsLoaded(true);
      markOnline();
    } else {
      markOfflineIfNetwork(presetsResult.reason);
    }
    if (settingsResult.status === 'fulfilled') {
      setSettings(settingsResult.value);
      markOnline();
    } else {
      markOfflineIfNetwork(settingsResult.reason);
    }
  }, [markOnline, markOfflineIfNetwork]);

  const refreshJobs = useCallback(async (): Promise<JobsResponse | null> => {
    try {
      const res = await api.getJobs(50);
      markOnline();

      const previousActive = activeRef.current;
      const nextActive = new Map<number, Job>();
      for (const job of res.jobs) {
        if (isActiveJob(job)) nextActive.set(job.id, job);
      }

      // Jobs que estavam ativos e não estão mais => terminaram (done/error).
      const finished: Job[] = [];
      previousActive.forEach((tracked, id) => {
        if (!nextActive.has(id)) {
          const latest = res.jobs.find((job) => job.id === id);
          finished.push(
            latest ?? {
              ...tracked,
              status: 'done',
              finished_at: tracked.finished_at ?? new Date().toISOString(),
            },
          );
        }
      });
      activeRef.current = nextActive;

      setJobs(res.jobs);
      setRunningJob(res.running ?? res.jobs.find((job) => job.status === 'running') ?? null);
      setQueuedCount(res.queued);

      if (finished.length > 0) {
        for (const job of finished) {
          if (job.status === 'error') {
            toast.error(`${jobTypeLabel(job.type)} falhou`, job.error ?? job.title);
          } else {
            toast.success(jobDoneTitle(job.type), job.title);
          }
        }
        // Um job terminou: atualiza partidas, biblioteca, status e ajustes.
        void refreshMatches();
        void refreshLibrary();
        void refreshStatus();
        void refreshSettings();
        setRefreshTick((tick) => tick + 1);
      }
      return res;
    } catch (error) {
      markOfflineIfNetwork(error);
      return null;
    }
  }, [markOnline, markOfflineIfNetwork, refreshLibrary, refreshMatches, refreshSettings, refreshStatus, toast]);

  const refreshAll = useCallback(async (): Promise<void> => {
    await Promise.allSettled([refreshStatus(), refreshMatches(), refreshLibrary(), refreshJobs(), refreshSettings()]);
  }, [refreshJobs, refreshLibrary, refreshMatches, refreshSettings, refreshStatus]);

  const applySettings = useCallback((next: Settings) => {
    setSettings(next);
  }, []);

  const trackJobs = useCallback((newJobs: Job[]) => {
    for (const job of newJobs) {
      if (job && isActiveJob(job)) activeRef.current.set(job.id, job);
    }
  }, []);

  // ---------------------------------------------------------------- bootstrap

  const boot = useCallback(async () => {
    setBootState('loading');
    setBootError(null);
    try {
      const data = await api.getStatus();
      setStatus(data);
      markOnline();
    } catch (error) {
      const err = toApiError(error);
      setBootError(err.isNetwork ? OFFLINE_TEXT : err.detail);
      setBootState('error');
      if (err.isNetwork) setConnectionLost(true);
      return;
    }
    setBootState('ready');
    await Promise.allSettled([refreshMatches(), refreshLibrary(), refreshJobs(), refreshSettings()]);
  }, [markOnline, refreshJobs, refreshLibrary, refreshMatches, refreshSettings]);

  const bootStarted = useRef(false);
  useEffect(() => {
    if (bootStarted.current) return;
    bootStarted.current = true;
    void boot();
  }, [boot]);

  const retryBoot = useCallback(() => {
    void boot();
  }, [boot]);

  // ---------------------------------------------------------------- polling

  const hasActive = runningJob !== null || queuedCount > 0;

  useEffect(() => {
    if (bootState !== 'ready') return;
    let cancelled = false;
    let timer = 0;
    let idleTicks = 0;

    async function tick() {
      if (cancelled) return;
      await refreshJobs();
      if (cancelled) return;
      if (activeRef.current.size === 0) {
        idleTicks += 1;
        if (idleTicks >= 5) {
          idleTicks = 0;
          await refreshStatus();
        }
      } else {
        idleTicks = 0;
      }
      schedule();
    }

    function schedule() {
      if (cancelled) return;
      const delay = activeRef.current.size > 0 || hasActive ? ACTIVE_POLL_MS : IDLE_POLL_MS;
      timer = window.setTimeout(() => {
        void tick();
      }, delay);
    }

    schedule();
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [bootState, hasActive, refreshJobs, refreshStatus]);

  // Ao voltar o foco para a janela, atualiza rapidamente (ex.: depois de fechar o CS2).
  useEffect(() => {
    if (bootState !== 'ready') return;
    const onFocus = () => {
      if (activeRef.current.size > 0) return;
      void refreshJobs();
      void refreshStatus();
    };
    window.addEventListener('focus', onFocus);
    return () => window.removeEventListener('focus', onFocus);
  }, [bootState, refreshJobs, refreshStatus]);

  const activeJobsCount = queuedCount + (runningJob ? 1 : 0);

  const value = useMemo<AppContextValue>(
    () => ({
      bootState,
      bootError,
      retryBoot,
      connectionLost,
      status,
      matches,
      matchesLoaded,
      matchesError,
      clips,
      clipsLoaded,
      jobs,
      runningJob,
      queuedCount,
      activeJobsCount,
      presets,
      resolutions,
      presetsLoaded,
      settings,
      refreshTick,
      refreshAll,
      refreshStatus,
      refreshMatches,
      refreshLibrary,
      refreshJobs,
      refreshSettings,
      applySettings,
      trackJobs,
    }),
    [
      bootState,
      bootError,
      retryBoot,
      connectionLost,
      status,
      matches,
      matchesLoaded,
      matchesError,
      clips,
      clipsLoaded,
      jobs,
      runningJob,
      queuedCount,
      activeJobsCount,
      presets,
      resolutions,
      presetsLoaded,
      settings,
      refreshTick,
      refreshAll,
      refreshStatus,
      refreshMatches,
      refreshLibrary,
      refreshJobs,
      refreshSettings,
      applySettings,
      trackJobs,
    ],
  );

  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;
}
