import type {
  AnalyzeResult,
  Clip,
  Cs2ImportResult,
  Cs2Replays,
  DownloadResult,
  InstallableTool,
  InstallToolsResult,
  Job,
  JobsResponse,
  MatchDetail,
  MatchSummary,
  PresetsResponse,
  RecentMatchesResult,
  RenderResult,
  Settings,
  Status,
  SteamCredentialsPayload,
  SteamStatus,
  SyncResult,
  UpdateStatus,
  UploadResult,
  UserStatus,
} from './types';

/**
 * Normalized API error.
 * - `status === 0` means the local server did not respond (network / proxy).
 * - `detail` is always the display-ready English message.
 * - `body` keeps the original JSON (e.g. `{ detail, needs_url: true }`).
 */
export class ApiError extends Error {
  readonly status: number;
  readonly detail: string;
  readonly body: unknown;

  constructor(status: number, detail: string, body?: unknown) {
    super(detail);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
    this.body = body;
  }

  /** `true` when the local backend could not be reached. */
  get isNetwork(): boolean {
    return this.status === 0;
  }

  /** `true` when the backend asks for a direct demo URL (422 + needs_url). */
  get needsUrl(): boolean {
    if (this.body && typeof this.body === 'object' && 'needs_url' in this.body) {
      return Boolean((this.body as { needs_url?: unknown }).needs_url);
    }
    return false;
  }

  /** Fixed error code returned by some endpoints (e.g. sync setup: "wrong_api_key", "wrong_share_code"). */
  get code(): string | null {
    if (this.body && typeof this.body === 'object') {
      const code = (this.body as { code?: unknown }).code;
      return typeof code === 'string' ? code : null;
    }
    return null;
  }

  /** Field the error points at, when the backend can tell: "api_key" | "auth_code" | "match_token". */
  get field(): string | null {
    if (this.body && typeof this.body === 'object') {
      const field = (this.body as { field?: unknown }).field;
      return typeof field === 'string' ? field : null;
    }
    return null;
  }
}

export function toApiError(error: unknown, fallback = 'Something went wrong. Try again.'): ApiError {
  if (error instanceof ApiError) return error;
  if (error instanceof Error && error.message) return new ApiError(0, error.message);
  return new ApiError(0, fallback);
}

function extractDetail(body: unknown, fallback: string): string {
  if (body && typeof body === 'object') {
    const record = body as Record<string, unknown>;
    const detail = record.detail;
    if (typeof detail === 'string' && detail.trim()) return detail.trim();
    if (Array.isArray(detail)) {
      // FastAPI validation errors: [{ loc, msg, type }]
      const parts = detail
        .map((item) => {
          if (typeof item === 'string') return item;
          if (item && typeof item === 'object' && 'msg' in item) {
            const msg = (item as { msg?: unknown }).msg;
            if (typeof msg === 'string') return msg;
          }
          return null;
        })
        .filter((part): part is string => Boolean(part));
      if (parts.length) return parts.join(' · ');
    }
    if (detail && typeof detail === 'object') {
      const nested = (detail as { message?: unknown }).message;
      if (typeof nested === 'string' && nested.trim()) return nested.trim();
    }
    if (typeof record.message === 'string' && record.message.trim()) return record.message.trim();
  }
  if (typeof body === 'string' && body.trim().length > 0 && body.trim().length <= 200 && !body.trim().startsWith('<')) {
    return body.trim();
  }
  return fallback;
}

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'DELETE';
  body?: unknown;
  formData?: FormData;
  signal?: AbortSignal;
}

const OFFLINE_MESSAGE = 'Could not reach the local server.';

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json' };
  let body: BodyInit | undefined;

  if (options.formData) {
    body = options.formData;
  } else if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json';
    body = JSON.stringify(options.body);
  }

  let response: Response;
  try {
    response = await fetch(path, {
      method: options.method ?? 'GET',
      headers,
      body,
      signal: options.signal,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error;
    throw new ApiError(0, OFFLINE_MESSAGE);
  }

  if (response.status === 204) return undefined as T;

  let text = '';
  try {
    text = await response.text();
  } catch {
    text = '';
  }

  let parsed: unknown = undefined;
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = text;
    }
  }

  if (!response.ok) {
    // Vite proxy / gateway with no body (or HTML) => local backend is down.
    const emptyish =
      parsed === undefined ||
      (typeof parsed === 'string' && (parsed.trim() === '' || parsed.trim().startsWith('<')));
    if (response.status >= 500 && emptyish) {
      throw new ApiError(0, OFFLINE_MESSAGE);
    }
    const fallback = `The server responded with error ${response.status}.`;
    throw new ApiError(response.status, extractDetail(parsed, fallback), parsed);
  }

  if (parsed === undefined) {
    throw new ApiError(0, OFFLINE_MESSAGE);
  }
  return parsed as T;
}

function list<T>(value: unknown): T[] {
  return Array.isArray(value) ? (value as T[]) : [];
}

export interface RenderPayload {
  moment_ids?: string[];
  preset?: string;
  resolution?: string;
}

/** Builds the EDL download URL (used in `<a download>`). */
export function buildEdlUrl(matchId: string, preset?: string, momentIds?: string[]): string {
  const params = new URLSearchParams();
  if (preset) params.set('preset', preset);
  const ids = (momentIds ?? []).filter(Boolean);
  if (ids.length) {
    // Contract: `moment_ids=m_1,m_2` (comma-separated list).
    params.set('moment_ids', ids.join(','));
  }
  const query = params.toString();
  return `/api/matches/${encodeURIComponent(matchId)}/edl${query ? `?${query}` : ''}`;
}

export const api = {
  // ---- status / steam ----
  async getStatus(): Promise<Status> {
    return request<Status>('/api/status');
  },
  putSteamCredentials(payload: SteamCredentialsPayload): Promise<{ steam: SteamStatus }> {
    return request<{ steam: SteamStatus }>('/api/steam/credentials', { method: 'PUT', body: payload });
  },
  syncSteam(): Promise<SyncResult> {
    return request<SyncResult>('/api/steam/sync', { method: 'POST', body: {} });
  },
  logoutSteam(): Promise<{ user: UserStatus }> {
    return request<{ user: UserStatus }>('/api/steam/logout', { method: 'POST', body: {} });
  },
  findRecentMatches(): Promise<RecentMatchesResult> {
    return request<RecentMatchesResult>('/api/steam/recent-matches', { method: 'POST', body: {} });
  },
  /** Guided sync setup: tests the codes with one Steam request, then saves them for the signed-in account. */
  setupSyncCodes(payload: { api_key?: string; auth_code?: string; match_token?: string }): Promise<{ steam: SteamStatus }> {
    return request<{ steam: SteamStatus }>('/api/steam/sync-setup', { method: 'POST', body: payload });
  },
  removeSyncCodes(): Promise<{ steam: SteamStatus }> {
    return request<{ steam: SteamStatus }>('/api/steam/credentials', { method: 'DELETE' });
  },
  addMatchByCode(shareCode: string): Promise<{ match: MatchSummary }> {
    return request<{ match: MatchSummary }>('/api/matches/code', {
      method: 'POST',
      body: { share_code: shareCode },
    });
  },

  // ---- matches ----
  async getMatches(): Promise<MatchSummary[]> {
    const data = await request<{ matches?: MatchSummary[] }>('/api/matches');
    return list<MatchSummary>(data?.matches);
  },
  getMatch(id: string): Promise<MatchDetail> {
    return request<MatchDetail>(`/api/matches/${encodeURIComponent(id)}`);
  },
  analyzeMatch(id: string, steamid?: string): Promise<AnalyzeResult> {
    return request<AnalyzeResult>(`/api/matches/${encodeURIComponent(id)}/analyze`, {
      method: 'POST',
      body: steamid ? { steamid } : {},
    });
  },
  downloadDemo(id: string, url?: string): Promise<DownloadResult> {
    return request<DownloadResult>(`/api/matches/${encodeURIComponent(id)}/download`, {
      method: 'POST',
      body: url ? { url } : {},
    });
  },
  renderHighlights(id: string, payload: RenderPayload): Promise<RenderResult> {
    return request<RenderResult>(`/api/matches/${encodeURIComponent(id)}/render`, {
      method: 'POST',
      body: payload,
    });
  },
  async uploadDemo(file: File): Promise<UploadResult> {
    const form = new FormData();
    form.append('file', file, file.name);
    return request<UploadResult>('/api/matches/upload', { method: 'POST', formData: form });
  },
  getCs2Replays(): Promise<Cs2Replays> {
    return request<Cs2Replays>('/api/cs2/replays');
  },
  importCs2Replays(names?: string[]): Promise<Cs2ImportResult> {
    return request<Cs2ImportResult>('/api/cs2/import', {
      method: 'POST',
      body: names && names.length ? { names } : {},
    });
  },

  // ---- jobs ----
  async getJobs(limit = 50): Promise<JobsResponse> {
    const data = await request<Partial<JobsResponse>>(`/api/jobs?limit=${limit}`);
    const jobs = list<Job>(data?.jobs);
    const running =
      data?.running ?? jobs.find((job) => job.status === 'running') ?? null;
    const queued =
      typeof data?.queued === 'number'
        ? data.queued
        : jobs.filter((job) => job.status === 'queued').length;
    return { jobs, running, queued };
  },

  // ---- library ----
  async getLibrary(): Promise<Clip[]> {
    const data = await request<{ clips?: Clip[] }>('/api/library');
    return list<Clip>(data?.clips);
  },
  deleteClip(id: string): Promise<void> {
    return request<void>(`/api/library/${encodeURIComponent(id)}`, { method: 'DELETE' });
  },

  // ---- presets / settings / tools ----
  async getPresets(): Promise<PresetsResponse> {
    const data = await request<Partial<PresetsResponse>>('/api/presets');
    return {
      presets: list(data?.presets),
      resolutions: list(data?.resolutions),
    };
  },
  getSettings(): Promise<Settings> {
    return request<Settings>('/api/settings');
  },
  putSettings(payload: Partial<Settings>): Promise<Settings> {
    return request<Settings>('/api/settings', { method: 'PUT', body: payload });
  },
  installTools(tool: 'all' | InstallableTool = 'all', force = false): Promise<InstallToolsResult> {
    return request<InstallToolsResult>('/api/tools/install', { method: 'POST', body: { tool, force } });
  },

  // ---- in-app updater. None of these sends a URL or a path: the backend decides everything. ----
  getUpdate(): Promise<UpdateStatus> {
    return request<UpdateStatus>('/api/update');
  },
  checkUpdate(): Promise<UpdateStatus> {
    return request<UpdateStatus>('/api/update/check', { method: 'POST', body: {} });
  },
  async installUpdate(): Promise<UpdateStatus> {
    const data = await request<{ update?: UpdateStatus }>('/api/update/install', { method: 'POST', body: {} });
    if (!data?.update) throw new ApiError(0, 'The update could not be started.');
    return data.update;
  },
  async cancelUpdate(): Promise<UpdateStatus> {
    const data = await request<{ update?: UpdateStatus }>('/api/update/cancel', { method: 'POST', body: {} });
    if (!data?.update) throw new ApiError(0, 'The update could not be cancelled.');
    return data.update;
  },
  async dismissUpdate(version: string): Promise<UpdateStatus> {
    const data = await request<{ update?: UpdateStatus }>('/api/update/dismiss', {
      method: 'POST',
      body: { version },
    });
    if (!data?.update) throw new ApiError(0, 'Could not hide this update.');
    return data.update;
  },
};
