/** Shared Steam links, format checks and copy for the sign-in / sync UI. */
import type { SyncField } from '../types';

/** Official Steam Help page: Counter-Strike 2 → "Access to Your Match History" (requires Steam sign-in). */
export const STEAM_HELP_MATCH_HISTORY_URL =
  'https://help.steampowered.com/en/wizard/HelpWithGameIssue/?appid=730&issueid=128';
export const STEAM_API_KEY_URL = 'https://steamcommunity.com/dev/apikey';

export const API_KEY_RE = /^[0-9a-fA-F]{32}$/;
export const AUTH_CODE_RE = /^[A-Za-z0-9]{4}-[A-Za-z0-9]{5}-[A-Za-z0-9]{4}$/;
/** Loose client-side check while typing; the backend applies the exact base-57 dictionary. */
export const MATCH_TOKEN_RE = /CSGO(?:-?[A-Za-z0-9]{5}){5}/;

export const SYNC_FIELD_ORDER: SyncField[] = ['match_token', 'auth_code', 'api_key'];

export const SYNC_FIELD_LABELS: Record<SyncField, string> = {
  match_token: 'Match token',
  auth_code: 'Authentication code',
  api_key: 'Steam Web API key',
};

/** Remove every whitespace character (pasted codes often come with spaces or line breaks). */
export function compactCode(value: string): string {
  return value.replace(/\s+/g, '');
}

/** Error query codes of the Steam sign-in callback → plain sentences. */
export const STEAM_LOGIN_ERRORS: Record<string, string> = {
  state: 'The sign-in session was not found or was already used. Try again.',
  expired: 'The sign-in session expired. Try again.',
  browser: 'The sign-in response did not come from this browser session. Try again.',
  cancelled: 'Sign-in was cancelled on Steam.',
  openid: "Steam's response could not be verified. Try again.",
  nonce: "Steam's response was stale or had already been used. Try again.",
  verify: 'Steam did not confirm the sign-in. Try again.',
  network: 'Could not reach Steam to confirm the sign-in. Check your connection and try again.',
};

/** Sentence shown under a field whose saved code stopped working (or that failed the test). */
export function syncBadgeSentence(field: SyncField, code: string | null | undefined, fallback: string | null | undefined): string {
  if (code === 'wrong_share_code' && field === 'match_token') {
    return 'Steam rejected this match token. Paste a newer token from your Steam page — an older token walks further back.';
  }
  if (code === 'wrong_auth_code' && field === 'auth_code') {
    return 'Steam rejected this Authentication code. Create or copy it again on the Steam page and paste it here.';
  }
  if (code === 'wrong_api_key' && field === 'api_key') {
    return 'Steam rejected this Web API key. Copy the full key from steamcommunity.com/dev/apikey and paste it here.';
  }
  return (fallback || '').trim() || 'Check this value on Steam and paste it again.';
}
