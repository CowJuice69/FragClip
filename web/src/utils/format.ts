import type { Job, MatchDetail, MatchStatus, MatchSummary, Moment } from '../types';

const nfInt = new Intl.NumberFormat('en-US');
const nf1 = new Intl.NumberFormat('en-US', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const nf1max = new Intl.NumberFormat('en-US', { maximumFractionDigits: 1 });
const nf2max = new Intl.NumberFormat('en-US', { maximumFractionDigits: 2 });

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

function pad2(value: number): string {
  return value < 10 ? `0${value}` : String(value);
}

function parseIso(iso: string | null | undefined): Date | null {
  if (!iso) return null;
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? null : date;
}

function sameDay(a: Date, b: Date): boolean {
  return (
    a.getFullYear() === b.getFullYear() &&
    a.getMonth() === b.getMonth() &&
    a.getDate() === b.getDate()
  );
}

function clock(date: Date): string {
  return `${pad2(date.getHours())}:${pad2(date.getMinutes())}`;
}

function monthDay(date: Date): string {
  return `${MONTHS[date.getMonth()]} ${date.getDate()}`;
}

/** "Today, 21:40" · "Yesterday, 23:05" · "Dec 26, 19:44" · "Dec 26, 2025, 19:44" */
export function formatMatchDate(iso: string | null | undefined, now: Date = new Date()): string {
  const date = parseIso(iso);
  if (!date) return '—';
  if (sameDay(date, now)) return `Today, ${clock(date)}`;
  const yesterday = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1);
  if (sameDay(date, yesterday)) return `Yesterday, ${clock(date)}`;
  if (date.getFullYear() === now.getFullYear()) return `${monthDay(date)}, ${clock(date)}`;
  return `${monthDay(date)}, ${date.getFullYear()}, ${clock(date)}`;
}

/** "Dec 27, 2026, 22:05" (or with seconds) */
export function formatDateTime(iso: string | null | undefined, withSeconds = false): string {
  const date = parseIso(iso);
  if (!date) return '—';
  const base = `${monthDay(date)}, ${date.getFullYear()}, ${clock(date)}`;
  return withSeconds ? `${base}:${pad2(date.getSeconds())}` : base;
}

/** "Dec 27 21:40" — used in metadata rows. */
export function formatCompactDateTime(iso: string | null | undefined): string {
  const date = parseIso(iso);
  if (!date) return '';
  return `${monthDay(date)} ${clock(date)}`;
}

/** "just now" · "2 min ago" · "3 h ago" · "2 days ago" */
export function timeAgo(iso: string | null | undefined, now: number = Date.now()): string {
  const date = parseIso(iso);
  if (!date) return '';
  const diff = Math.max(0, now - date.getTime());
  const minutes = Math.floor(diff / 60_000);
  if (minutes < 1) return 'just now';
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  const days = Math.floor(hours / 24);
  if (days === 1) return '1 day ago';
  if (days < 30) return `${days} days ago`;
  return `on ${monthDay(date)}, ${date.getFullYear()}`;
}

/** "0:31" · "1:02:05" */
export function formatDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined || !Number.isFinite(seconds) || seconds < 0) {
    return '—';
  }
  const total = Math.round(seconds);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  return h > 0 ? `${h}:${pad2(m)}:${pad2(s)}` : `${m}:${pad2(s)}`;
}

/** "77.4 MB" */
export function formatBytes(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined || !Number.isFinite(bytes) || bytes < 0) return '—';
  if (bytes < 1024) return `${nfInt.format(bytes)} B`;
  const kb = bytes / 1024;
  if (kb < 1024) return `${nf1max.format(kb)} KB`;
  const mb = kb / 1024;
  if (mb < 1024) return `${nf1max.format(mb)} MB`;
  return `${nf2max.format(mb / 1024)} GB`;
}

export function formatInt(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—';
  return nfInt.format(value);
}

/** ADR with 1 decimal place ("91.2"). */
export function formatAdr(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—';
  return nf1.format(value);
}

/** "41.7%" */
export function formatPct(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—';
  return `${nf1.format(value)}%`;
}

export function formatNumber(value: number | null | undefined, fallback = '—'): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return fallback;
  return nfInt.format(value);
}

export function formatScore(us: number | null | undefined, them: number | null | undefined): string {
  if (us === null || us === undefined || them === null || them === undefined) return '—';
  return `${us}\u2013${them}`;
}

/** "CJ" for "CowJuice" · "JS" for "João Silva" · "FC" when empty. */
export function initials(name: string | null | undefined): string {
  const clean = (name ?? '').trim();
  if (!clean) return 'FC';
  const words = clean.split(/[\s_.-]+/).filter(Boolean);
  if (words.length >= 2) {
    return `${Array.from(words[0])[0]}${Array.from(words[words.length - 1])[0]}`.toUpperCase();
  }
  const chars = Array.from(words[0]);
  if (chars.length === 1) return chars[0].toUpperCase();
  // camelCase: "CowJuice" -> "CJ"
  const innerUpper = chars.slice(1).find((ch) => ch !== ch.toLowerCase() && ch === ch.toUpperCase());
  if (innerUpper && /[A-Za-zÀ-ÿ]/.test(innerUpper)) {
    return `${chars[0]}${innerUpper}`.toUpperCase();
  }
  return `${chars[0]}${chars[1]}`.toUpperCase();
}

/** "7656119…4821" */
export function shortSteamId(steamid: string | null | undefined, fallback = 'Steam not linked'): string {
  if (!steamid) return fallback;
  if (steamid.length <= 12) return steamid;
  return `${steamid.slice(0, 7)}…${steamid.slice(-4)}`;
}

/** "AMD Radeon RX 7600" -> "RX 7600" */
export function shortGpuName(name: string | null | undefined): string {
  const clean = (name ?? '').trim();
  if (!clean) return '—';
  return clean
    .replace(/^AMD\s+(Radeon\s+)?/i, '')
    .replace(/^NVIDIA\s+(GeForce\s+)?/i, '')
    .replace(/^Intel(\(R\))?\s+(Arc\s+)?/i, '')
    .trim() || clean;
}

/** Strip accents and case: "Competitivo" -> "competitivo". */
export function normalizeText(value: string | null | undefined): string {
  return (value ?? '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .trim();
}

export function modeKey(mode: string | null | undefined): string {
  const key = normalizeText(mode);
  if (key === 'competitive') return 'competitivo';
  if (key === 'premier') return 'premier';
  if (key === 'wingman') return 'wingman';
  return key;
}

/** Display label for the stored backend mode value ("Competitivo" -> "Competitive"). */
export function modeLabel(mode: string | null | undefined): string {
  const key = modeKey(mode);
  if (key === 'competitivo') return 'Competitive';
  if (key === 'premier') return 'Premier';
  if (key === 'wingman') return 'Wingman';
  return (mode ?? '').trim();
}

/** "de_mirage" -> "Mirage" · "de_dust2" -> "Dust2" */
export function prettyMapName(mapKey: string | null | undefined): string {
  const clean = (mapKey ?? '').trim();
  if (!clean) return '';
  return clean
    .replace(/^(de|cs|ar)_/i, '')
    .split('_')
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(' ');
}

export function shortShareCode(shareCode: string | null | undefined): string {
  if (!shareCode) return '';
  return shareCode.length > 15 ? `${shareCode.slice(0, 14)}…` : shareCode;
}

/** Display name for a match (map name > map key > short share code > "Match"). */
export function matchTitle(match: Pick<MatchSummary, 'map_name' | 'map' | 'share_code'>): string {
  const mapName = (match.map_name ?? '').trim();
  if (mapName) return mapName;
  const pretty = prettyMapName(match.map);
  if (pretty) return pretty;
  const code = shortShareCode(match.share_code);
  if (code) return code;
  return 'Match';
}

export interface StatusPillInfo {
  label: string;
  tone: 'clipes' | 'pronta' | 'baixar' | 'exp' | 'erro';
  dot: boolean;
}

export function statusPillInfo(status: MatchStatus | string, clipsCount: number): StatusPillInfo {
  switch (status) {
    case 'rendered':
      return {
        label: `${formatInt(clipsCount)} ${clipsCount === 1 ? 'CLIP' : 'CLIPS'}`,
        tone: 'clipes',
        dot: false,
      };
    case 'analyzed':
      return { label: 'READY TO RENDER', tone: 'pronta', dot: true };
    case 'demo_ready':
      return { label: 'DEMO READY', tone: 'pronta', dot: true };
    case 'new':
      return { label: 'DOWNLOAD DEMO', tone: 'baixar', dot: true };
    case 'expired':
      return { label: 'DEMO EXPIRED', tone: 'exp', dot: false };
    case 'error':
      return { label: 'ERROR', tone: 'erro', dot: true };
    default:
      return { label: String(status ?? '').toUpperCase() || '—', tone: 'exp', dot: false };
  }
}

/** Visual category of a tag: ace (gold), cl (blue), awk (orange), hs (red), '' (neutral). */
export function tagClass(tag: string): '' | 'ace' | 'cl' | 'awk' | 'hs' {
  const t = tag.trim().toUpperCase();
  if (!t) return '';
  if (/\bACE\b/.test(t) || /^[2-5]K$/.test(t)) return 'ace';
  if (t.startsWith('CLUTCH')) return 'cl';
  if (/\bAWP\b/.test(t)) return 'awk';
  if (/\bHEADSHOT\b/.test(t) || /\bHS\b/.test(t) || /^HS$/.test(t)) return 'hs';
  return '';
}

export function sideLabel(side: string | null | undefined): string | null {
  if (!side) return null;
  const key = side.toLowerCase();
  if (key === 'attack' || key === 't') return 'attack';
  if (key === 'defense' || key === 'defence' || key === 'ct') return 'defense';
  return side;
}

export function featuredNameFromMoments(
  moments: Moment[] | null | undefined,
  fallback?: string | null,
): string {
  const withName = (moments ?? []).find((m) => (m.featured_name ?? '').trim().length > 0);
  if (withName?.featured_name) return withName.featured_name;
  if (fallback && fallback.trim()) return fallback;
  return '—';
}

export function sortByRank(moments: Moment[] | null | undefined): Moment[] {
  return [...(moments ?? [])].sort((a, b) => (a.rank ?? 0) - (b.rank ?? 0));
}

export function clamp01(value: number | null | undefined): number {
  if (value === null || value === undefined || !Number.isFinite(value)) return 0;
  return Math.min(1, Math.max(0, value));
}

export function rankClass(score: number | null | undefined): 'hi' | 'mid' | 'lo' {
  const value = score ?? 0;
  if (value >= 98) return 'hi';
  if (value >= 80) return 'mid';
  return 'lo';
}

export type PresetTone = 'clean' | 'flash' | 'hype' | 'default';

export function presetTone(id: string | null | undefined): PresetTone {
  if (id === 'clean') return 'clean';
  if (id === 'flash') return 'flash';
  if (id === 'hype') return 'hype';
  return 'default';
}

// ---- jobs ----

export function jobTypeLabel(type: Job['type']): string {
  switch (type) {
    case 'render':
      return 'Render';
    case 'download':
      return 'Download';
    case 'analyze':
      return 'Analysis';
    case 'tools_install':
      return 'Tool install';
    default:
      return type ? type.charAt(0).toUpperCase() + type.slice(1) : 'Job';
  }
}

export function jobRunningVerb(type: Job['type']): string {
  switch (type) {
    case 'render':
      return 'Recording';
    case 'download':
      return 'Downloading';
    case 'analyze':
      return 'Analyzing';
    case 'tools_install':
      return 'Installing';
    default:
      return 'Running';
  }
}

export function jobDoneTitle(type: Job['type']): string {
  switch (type) {
    case 'render':
      return 'Render finished';
    case 'download':
      return 'Download finished';
    case 'analyze':
      return 'Analysis finished';
    case 'tools_install':
      return 'Tools installed';
    default:
      return 'Task finished';
  }
}

export function jobStatusLabel(status: Job['status']): string {
  switch (status) {
    case 'queued':
      return 'Queued';
    case 'running':
      return 'Running';
    case 'done':
      return 'Done';
    case 'error':
      return 'Error';
    default:
      return status;
  }
}

export function isActiveJob(job: Job): boolean {
  return job.status === 'queued' || job.status === 'running';
}

/** Secondary text for an in-progress job (subtitle + message). */
export function jobDetailLine(job: Job): string {
  return [job.subtitle, job.message]
    .map((part) => (part ?? '').trim())
    .filter(Boolean)
    .join(' · ');
}

/** Featured POV: uses the featured steamid when available, otherwise the first moment. */
export function featuredNameForDetail(detail: MatchDetail): string {
  const moments = detail.moments ?? [];
  if (detail.featured_steamid) {
    const match = moments.find((m) => m.featured_steamid === detail.featured_steamid && m.featured_name);
    if (match?.featured_name) return match.featured_name;
  }
  return featuredNameFromMoments(moments, detail.player_name);
}

export function plural(count: number, singular: string, pluralForm: string): string {
  return `${formatInt(count)} ${count === 1 ? singular : pluralForm}`;
}
