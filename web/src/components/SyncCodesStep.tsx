import { useEffect, useMemo, useRef, useState, type ChangeEvent, type FormEvent } from 'react';
import { api, toApiError } from '../api';
import { useApp } from '../context/AppContext';
import { useToast } from '../context/ToastContext';
import { useSteamSync } from '../hooks/useSteamSync';
import type { SteamStatus, SyncField, UserStatus } from '../types';
import {
  API_KEY_RE,
  AUTH_CODE_RE,
  MATCH_TOKEN_RE,
  STEAM_API_KEY_URL,
  STEAM_HELP_MATCH_HISTORY_URL,
  compactCode,
  syncBadgeSentence,
} from '../utils/steam';
import { AlertIcon, CheckIcon, ExternalIcon, InfoIcon, TrashIcon } from './Icons';
import { Spinner } from './Feedback';

type BadgeKind = 'ok' | 'needs' | 'check';

interface Badge {
  kind: BadgeKind;
  text: string;
  hint: string;
}

const BADGE_TEXT: Record<BadgeKind, string> = {
  ok: 'OK',
  needs: 'Needs updating',
  check: 'Check this',
};

interface FieldRowProps {
  id: string;
  field: SyncField;
  label: string;
  value: string;
  type: 'text' | 'password';
  placeholder: string;
  help: string;
  badge: Badge | null;
  extraHint?: string | null;
  link?: { href: string; label: string };
  maxLength?: number;
  onChange: (event: ChangeEvent<HTMLInputElement>) => void;
  onBlur?: () => void;
}

function FieldRow({ id, field, label, value, type, placeholder, help, badge, extraHint, link, maxLength, onChange, onBlur }: FieldRowProps) {
  const describedBy = `${id}-help`;
  return (
    <div className={`sync-field${badge ? ` sf-${badge.kind}` : ''}`} data-field={field}>
      <div className="sf-head">
        <label className="field-label" htmlFor={id}>
          {label}
        </label>
        {badge ? (
          <span className={`sf-badge ${badge.kind}`} role="status">
            <span className="d" aria-hidden="true" />
            {badge.text}
          </span>
        ) : null}
      </div>
      <div className="sf-input-row">
        <input
          id={id}
          className="input sf-input"
          type={type}
          value={value}
          onChange={onChange}
          onBlur={onBlur}
          placeholder={placeholder}
          maxLength={maxLength}
          autoComplete="new-password"
          autoCapitalize="off"
          autoCorrect="off"
          spellCheck={false}
          aria-describedby={describedBy}
          aria-invalid={badge?.kind === 'check' ? true : undefined}
        />
        {link ? (
          <a className="btn sm sf-link" href={link.href} target="_blank" rel="noreferrer">
            <ExternalIcon size={13} />
            {link.label}
          </a>
        ) : null}
      </div>
      <div className="sf-lines" id={describedBy}>
        <span className="sf-help">{help}</span>
        {extraHint ? <span className="sf-extra">{extraHint}</span> : null}
        {badge && badge.kind !== 'ok' ? (
          <span className={`sf-sentence ${badge.kind}`} role={badge.kind === 'check' ? 'alert' : undefined}>
            {badge.hint}
          </span>
        ) : null}
      </div>
    </div>
  );
}

/**
 * Optional guided step to keep the full match history in sync (GetNextMatchSharingCode).
 * The SteamID64 comes from the signed-in account; the user only enters the match token,
 * the Authentication code and a Steam Web API key. Codes are tested with ONE request, saved
 * only on success, and the Authentication code and API key are never shown again.
 */
export function SyncCodesStep({ steam, user }: { steam: SteamStatus; user: UserStatus }) {
  const { refreshStatus } = useApp();
  const { sync } = useSteamSync();
  const toast = useToast();

  const sameAccount = Boolean(user.signed_in && user.steamid && steam.steamid === user.steamid);
  const configured = Boolean(sameAccount && steam.configured);
  const savedToken = sameAccount ? steam.known_share_code ?? '' : '';
  const savedAuth = Boolean(sameAccount && steam.auth_code_set);
  const savedKey = Boolean(sameAccount && steam.api_key_set);
  const suggestion = sameAccount ? steam.suggested_share_code ?? '' : '';
  const statusField = sameAccount ? (steam.error_field ?? null) : null;
  const statusCode = sameAccount ? steam.error_code ?? null : null;

  const [matchToken, setMatchToken] = useState(savedToken || suggestion);
  const [authCode, setAuthCode] = useState('');
  const [apiKey, setApiKey] = useState('');
  const [badges, setBadges] = useState<Partial<Record<SyncField, Badge>>>({});
  const [edited, setEdited] = useState<Partial<Record<SyncField, boolean>>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [removing, setRemoving] = useState(false);
  const tokenEdited = useRef(false);
  const accountRef = useRef(user.steamid);

  // Prefill the match token with the saved value, else the oldest token from the recent matches.
  useEffect(() => {
    if (tokenEdited.current) return;
    const next = savedToken || suggestion;
    setMatchToken((prev) => (prev === next ? prev : next));
  }, [savedToken, suggestion]);

  // Switching accounts starts from a clean form.
  useEffect(() => {
    if (accountRef.current === user.steamid) return;
    accountRef.current = user.steamid;
    tokenEdited.current = false;
    setMatchToken(savedToken || suggestion);
    setAuthCode('');
    setApiKey('');
    setBadges({});
    setEdited({});
    setFormError(null);
  }, [user.steamid, savedToken, suggestion]);

  // A new sync result from the server supersedes local "edited" markers (status badge takes over).
  useEffect(() => {
    setEdited({});
  }, [statusField, statusCode]);

  const tokenCompact = compactCode(matchToken);
  const authCompact = compactCode(authCode);
  const keyCompact = compactCode(apiKey);

  const formatErrors = useMemo<Record<SyncField, string | null>>(
    () => ({
      match_token:
        tokenCompact.length > 0 && !MATCH_TOKEN_RE.test(tokenCompact)
          ? 'A match token looks like CSGO-XXXXX-XXXXX-XXXXX-XXXXX-XXXXX.'
          : null,
      auth_code:
        authCompact.length > 0 && !AUTH_CODE_RE.test(authCompact)
          ? 'The Authentication code format is AAAA-AAAAA-AAAA.'
          : null,
      api_key:
        keyCompact.length > 0 && !API_KEY_RE.test(keyCompact)
          ? 'The API key has 32 letters (a–f) and digits.'
          : null,
    }),
    [authCompact, keyCompact, tokenCompact],
  );

  const badgeFor = (field: SyncField): Badge | null => {
    if (formatErrors[field]) return { kind: 'check', text: BADGE_TEXT.check, hint: formatErrors[field] as string };
    const explicit = badges[field];
    if (explicit) return explicit;
    if (statusField === field && !edited[field]) {
      return {
        kind: 'needs',
        text: BADGE_TEXT.needs,
        hint: syncBadgeSentence(field, statusCode, steam.error),
      };
    }
    if (configured) return { kind: 'ok', text: BADGE_TEXT.ok, hint: 'Saved and verified with Steam.' };
    return null;
  };

  const editField = (field: SyncField, setter: (value: string) => void) => (event: ChangeEvent<HTMLInputElement>) => {
    const value = event.target.value;
    setter(value);
    if (field === 'match_token') tokenEdited.current = true;
    setEdited((prev) => (prev[field] ? prev : { ...prev, [field]: true }));
    setBadges((prev) => {
      if (!prev[field]) return prev;
      const next = { ...prev };
      delete next[field];
      return next;
    });
    setFormError(null);
  };

  const handleSave = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (saving || removing) return;
    if (formatErrors.match_token || formatErrors.auth_code || formatErrors.api_key) {
      const next: Partial<Record<SyncField, Badge>> = {};
      (['match_token', 'auth_code', 'api_key'] as SyncField[]).forEach((field) => {
        const message = formatErrors[field];
        if (message) next[field] = { kind: 'check', text: BADGE_TEXT.check, hint: message };
      });
      setBadges(next);
      setFormError(null);
      return;
    }
    const payload: { api_key?: string; auth_code?: string; match_token?: string } = {};
    if (apiKey.trim()) payload.api_key = apiKey;
    if (authCode.trim()) payload.auth_code = authCode;
    if (matchToken.trim()) payload.match_token = matchToken;

    setSaving(true);
    setFormError(null);
    try {
      const result = await api.setupSyncCodes(payload);
      const savedSteam = result.steam;
      const stillSameAccount = Boolean(user.steamid && savedSteam.steamid === user.steamid);
      setBadges({});
      setEdited({});
      setApiKey('');
      setAuthCode('');
      tokenEdited.current = false;
      if (stillSameAccount) setMatchToken(savedSteam.known_share_code ?? savedToken);
      await refreshStatus();
      toast.success('Sync codes saved', 'Verified with Steam. Syncing your match history now…');
      await sync();
    } catch (error) {
      const apiError = toApiError(error);
      const field = apiError.field as SyncField | null;
      if (field === 'match_token' || field === 'auth_code' || field === 'api_key') {
        const typed =
          field === 'match_token' ? tokenCompact.length > 0 : field === 'auth_code' ? authCompact.length > 0 : keyCompact.length > 0;
        const hasSaved = field === 'match_token' ? Boolean(savedToken) : field === 'auth_code' ? savedAuth : savedKey;
        const kind: BadgeKind = typed || !hasSaved ? 'check' : 'needs';
        setBadges({ [field]: { kind, text: BADGE_TEXT[kind], hint: apiError.detail } });
        setFormError(null);
      } else {
        // e.g. Steam unavailable / 403 that cannot be attributed: do not guess which field is wrong.
        setFormError(apiError.detail);
      }
    } finally {
      setSaving(false);
    }
  };

  const handleRemove = async () => {
    if (removing || saving) return;
    setRemoving(true);
    setFormError(null);
    try {
      const result = await api.removeSyncCodes();
      setBadges({});
      setEdited({});
      setApiKey('');
      setAuthCode('');
      tokenEdited.current = false;
      setMatchToken(result.steam.suggested_share_code ?? '');
      await refreshStatus();
      toast.success(
        'Sync codes removed',
        'The API key, Authentication code and match token were removed from this PC. Your matches and clips stay.',
      );
    } catch (error) {
      const detail = toApiError(error).detail;
      setFormError(detail);
      toast.error('Could not remove the sync codes', detail);
    } finally {
      setRemoving(false);
    }
  };

  const prefilled = !savedToken && Boolean(suggestion) && !tokenEdited.current && tokenCompact === compactCode(suggestion);
  const anyFormatError = Boolean(formatErrors.match_token || formatErrors.auth_code || formatErrors.api_key);

  return (
    <div className="sync-step">
      <div className="sync-top">
        <a className="btn primary lg sync-open" href={STEAM_HELP_MATCH_HISTORY_URL} target="_blank" rel="noreferrer">
          <ExternalIcon size={15} />
          Open your codes on Steam
        </a>
        <p>
          On the Steam page, open <b>Access to Your Match History</b> and copy the two values shown below. Steam asks
          you to sign in there — this is the same account you signed in with.
        </p>
      </div>

      <div className="where-look" aria-label="Where to look on the Steam page — example only">
        <div className="wl-head">
          <span className="wl-title">Where to look</span>
          <span className="wl-example">Example only — not real codes</span>
        </div>
        <div className="wl-mock" aria-hidden="true">
          <div className="wl-mock-bar">
            <span className="wl-dot" />
            <span className="wl-dot" />
            <span className="wl-dot" />
            <span className="wl-mock-url">help.steampowered.com · Counter-Strike 2</span>
          </div>
          <div className="wl-mock-body">
            <div className="wl-mock-title">Access to Your Match History</div>
            <div className="wl-mock-sub">The values on your Steam page are different from this example.</div>
            <div className="wl-row">
              <div className="wl-label">Your most recently completed match token</div>
              <div className="wl-value outline">
                <span>CSGO-XXXXX-XXXXX-XXXXX-XXXXX-XXXXX</span>
              </div>
            </div>
            <div className="wl-row">
              <div className="wl-label">Authentication Code</div>
              <div className="wl-value outline short">
                <span>XXXX-XXXXX-XXXX</span>
              </div>
            </div>
            <div className="wl-tip">
              Copy each outlined value into the field with the same name below. Do not copy the example text itself.
            </div>
          </div>
        </div>
      </div>

      <form className="sync-form" onSubmit={(event) => void handleSave(event)} noValidate>
        {formError ? (
          <div className="inline-alert bad sync-form-error" role="alert">
            <AlertIcon size={15} />
            <span>{formError}</span>
          </div>
        ) : null}

        <FieldRow
          id="sync-match-token"
          field="match_token"
          label="Match token"
          value={matchToken}
          type="text"
          placeholder="CSGO-XXXXX-XXXXX-XXXXX-XXXXX-XXXXX"
          help="One match share code from your history. Sync starts here and walks forward to newer matches."
          extraHint={
            prefilled
              ? 'Prefilled with the oldest token from your recent matches — paste an older token to go further back.'
              : savedToken
                ? 'Saved. Replace it with an older token if you want matches before this one.'
                : null
          }
          badge={badgeFor('match_token')}
          maxLength={90}
          onChange={editField('match_token', setMatchToken)}
        />

        <FieldRow
          id="sync-auth-code"
          field="auth_code"
          label="Authentication code"
          value={authCode}
          type="password"
          placeholder={savedAuth ? 'Saved — leave blank to keep' : 'XXXX-XXXXX-XXXX'}
          help="Lets FragClip read your own match history from Steam. It stays hidden and only on this PC."
          badge={badgeFor('auth_code')}
          maxLength={64}
          onChange={editField('auth_code', setAuthCode)}
        />

        <FieldRow
          id="sync-api-key"
          field="api_key"
          label="Steam Web API key"
          value={apiKey}
          type="password"
          placeholder={savedKey ? 'Saved — leave blank to keep' : '32 letters and digits'}
          help="Steam's match history endpoint requires a Web API key. FragClip uses it only for this local sync."
          badge={badgeFor('api_key')}
          link={{ href: STEAM_API_KEY_URL, label: 'Get an API key' }}
          maxLength={80}
          onChange={editField('api_key', setApiKey)}
        />

        <div className="sync-actions">
          <button type="submit" className="btn primary lg sync-save" disabled={saving || removing || anyFormatError}>
            {saving ? <Spinner size={14} /> : <CheckIcon size={13} />}
            {saving ? 'Testing with Steam…' : 'Save and continue'}
          </button>
          {configured || savedAuth || savedKey || savedToken ? (
            <button type="button" className="btn ghost sync-remove" onClick={() => void handleRemove()} disabled={removing || saving}>
              {removing ? <Spinner size={14} /> : <TrashIcon size={14} />}
              {removing ? 'Removing…' : 'Remove codes'}
            </button>
          ) : null}
          <span className="hint sync-actions-hint">
            <InfoIcon size={14} />
            Codes are tested with one Steam request before saving. The Authentication code and API key are never shown
            again after saving, and nothing is logged.
          </span>
        </div>
      </form>
    </div>
  );
}
