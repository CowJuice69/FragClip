/**
 * FragClip API contract types (docs/API.md, v1).
 * Fields marked optional/nullable are handled defensively in the frontend.
 */

export type MatchStatus =
  | 'new'
  | 'demo_ready'
  | 'analyzed'
  | 'rendered'
  | 'expired'
  | 'error';

export type MatchSource = 'steam' | 'manual' | 'upload' | 'cs2';

export interface MatchSummary {
  id: string;
  share_code: string | null;
  map: string | null;
  map_name: string | null;
  mode: string | null;
  played_at: string | null;
  result: 'win' | 'loss' | string | null;
  score_us: number | null;
  score_them: number | null;
  kills: number | null;
  deaths: number | null;
  assists: number | null;
  adr: number | null;
  hs_pct: number | null;
  player_name: string | null;
  status: MatchStatus;
  source: MatchSource;
  has_demo: boolean;
  moments_count: number;
  clips_count: number;
  error: string | null;
  created_at: string;
}

export type MomentSide = 'attack' | 'defense' | string;

export interface MomentEvent {
  tick: number;
  type: 'kill' | 'round_end' | 'bomb_planted' | 'bomb_defused' | 'bomb_exploded' | string;
  label: string;
  weapon?: string | null;
  headshot?: boolean | null;
  victim?: string | null;
}

export interface Moment {
  id: string;
  rank: number;
  score: number;
  title: string;
  round: number | null;
  side: MomentSide | null;
  tags: string[];
  kills?: number | null;
  start_tick?: number | null;
  end_tick?: number | null;
  duration_s: number | null;
  lead_in_s?: number | null;
  lead_out_s?: number | null;
  featured_steamid?: string | null;
  featured_name?: string | null;
  reason?: string | null;
  events?: MomentEvent[];
}

export interface PlayerStats {
  steamid: string | null;
  name: string | null;
  kills: number | null;
  deaths: number | null;
  assists: number | null;
  adr: number | null;
  hs_pct: number | null;
  featured: boolean;
}

export interface TeamStats {
  score: number | null;
  players: PlayerStats[];
}

export interface RoundInfo {
  index: number;
  winner: 'CT' | 'T' | string | null;
  result: 'win' | 'loss' | string | null;
  start_tick?: number | null;
  end_tick?: number | null;
  has_moment: boolean;
}

export interface DemoInfo {
  path: string | null;
  size_bytes: number | null;
  tickrate: number | null;
  downloaded_at: string | null;
}

export interface MatchDetail extends MatchSummary {
  teams: { CT?: TeamStats | null; T?: TeamStats | null } | null;
  featured_steamid?: string | null;
  rounds: RoundInfo[];
  moments: Moment[];
  demo: DemoInfo | null;
}

export interface Clip {
  id: string;
  match_id: string;
  moment_id: string;
  title: string;
  map: string | null;
  map_name: string | null;
  player_name: string | null;
  tags: string[];
  score: number | null;
  preset: string;
  resolution: string;
  duration_s: number | null;
  size_bytes: number | null;
  created_at: string;
  url: string;
  thumb_url: string | null;
}

export type JobType = 'render' | 'download' | 'analyze' | 'tools_install' | string;
export type JobStatus = 'queued' | 'running' | 'done' | 'error';

export interface Job {
  id: number;
  type: JobType;
  status: JobStatus;
  title: string;
  subtitle: string | null;
  progress: number | null;
  phase: string | null;
  message: string | null;
  match_id: string | null;
  moment_id: string | null;
  clip_id: string | null;
  error: string | null;
  created_at: string | null;
  started_at: string | null;
  finished_at: string | null;
}

export interface JobsResponse {
  jobs: Job[];
  running: Job | null;
  queued: number;
}

export interface ToolStatus {
  ok: boolean;
  path: string | null;
  version: string | null;
}

export interface ToolsStatus {
  cs2: ToolStatus;
  steam_running: boolean;
  hlae: ToolStatus;
  ffmpeg: ToolStatus;
  plugin: ToolStatus;
  gpu: { name: string | null } | null;
  agent: { online: boolean } | null;
}

export interface SteamStatus {
  configured: boolean;
  api_key_set: boolean;
  auth_code_set: boolean;
  steamid: string | null;
  known_share_code: string | null;
  cursor: string | null;
  last_sync_at: string | null;
  error: string | null;
  /** Structured code of the last sync failure ("wrong_share_code", "wrong_api_key", "wrong_auth_code", "steam_unavailable"). */
  error_code?: string | null;
  /** Field the last sync failure points at: "match_token" | "auth_code" | "api_key" | null. */
  error_field?: SyncField | null;
  /** Oldest share code derived from the recent matches already found for the signed-in account. */
  suggested_share_code?: string | null;
}

export type SyncField = 'api_key' | 'auth_code' | 'match_token';

export interface UserStatus {
  steamid: string | null;
  name: string | null;
  avatar: string | null;
  signed_in: boolean;
}

export interface RecentMatchesResult {
  added: number;
  already_known: number;
  skipped: number;
  expired: number;
  total: number;
  matches: MatchSummary[];
}

export interface Status {
  version: string;
  user: UserStatus | null;
  steam: SteamStatus;
  tools: ToolsStatus;
  stats: { matches: number; demos: number; clips: number };
}

export interface Preset {
  id: string;
  name: string;
  description: string;
}

export interface Resolution {
  id: string;
  label: string;
  width: number;
  height: number;
  fps: number;
}

export interface PresetsResponse {
  presets: Preset[];
  resolutions: Resolution[];
}

export interface Settings {
  default_preset: string;
  default_resolution: string;
  top_n: number;
  lead_in_s: number;
  lead_out_s: number;
  /** Background update check at start (at most one GitHub request per 6 hours). */
  auto_check_updates: boolean;
}

// ---- in-app updater (docs/API.md) ----

export interface UpdateReleaseInfo {
  version: string;
  tag: string | null;
  name: string | null;
  notes: string;
  prerelease: boolean;
  published_at: string | null;
  release_url: string | null;
  size: number | null;
}

export type UpdatePhase = 'idle' | 'starting' | 'downloading' | 'verifying' | 'extracting' | 'restarting' | 'error';

export interface UpdateInstallState {
  phase: UpdatePhase;
  progress: number;
  message: string;
  error: string | null;
  error_code: string | null;
  target_version: string | null;
  release_url: string | null;
}

export interface UpdateCheckResult {
  ok: boolean;
  error: string | null;
  error_code: string | null;
}

export interface UpdateStatus {
  current_version: string;
  packaged: boolean;
  install_supported: boolean;
  install_blocked_reason: string | null;
  checked_at: string | null;
  last_check_error: string | null;
  /** Newest release on GitHub when it is newer than this build (even if hidden with "Later"). */
  latest: UpdateReleaseInfo | null;
  /** The update to show in the banner: newer than this build and not hidden with "Later". */
  available: UpdateReleaseInfo | null;
  prerelease: boolean;
  dismissed_version: string | null;
  auto_check: boolean;
  releases_url: string;
  install: UpdateInstallState;
  /** Only present in the answer of POST /api/update/check. */
  check?: UpdateCheckResult;
}

export interface SteamCredentialsPayload {
  api_key?: string;
  steamid?: string;
  auth_code?: string;
  known_share_code?: string;
}

export interface SyncResult {
  added: number;
  total: number;
  matches: MatchSummary[];
}

export interface UploadResult {
  match: MatchSummary;
  job: Job | null;
}

export interface Cs2ReplayDemo {
  name: string;
  size_bytes: number;
  modified_at: string;
}

export interface Cs2Replays {
  dir: string | null;
  dir_exists: boolean;
  demos: Cs2ReplayDemo[];
}

export interface Cs2ImportResult {
  dir: string;
  found: number;
  imported: { match: MatchSummary; job: Job | null }[];
  skipped: number;
  errors: string[];
}

export interface AnalyzeResult {
  job: Job;
}

export interface DownloadResult {
  job: Job | null;
  message?: string;
}

export interface RenderResult {
  jobs: Job[];
}

export type InstallableTool = 'hlae' | 'ffmpeg' | 'plugin';

export interface InstallToolsResult {
  job: Job;
}
