import { useCallback, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api, toApiError } from '../api';
import { useApp } from '../context/AppContext';
import { useToast } from '../context/ToastContext';
import { formatInt } from '../utils/format';

/** "Sign out": clears the stored SteamID, name and avatar; matches and clips stay. */
export function useSteamLogout(): { signingOut: boolean; signOut: () => Promise<void> } {
  const { refreshStatus, refreshMatches } = useApp();
  const toast = useToast();
  const [signingOut, setSigningOut] = useState(false);

  const signOut = useCallback(async () => {
    if (signingOut) return;
    setSigningOut(true);
    try {
      await api.logoutSteam();
      toast.success(
        'Signed out',
        'Your SteamID, name and avatar were removed from FragClip. Your matches and clips stay on this PC.',
      );
      await Promise.allSettled([refreshStatus(), refreshMatches()]);
    } catch (error) {
      toast.error('Could not sign out', toApiError(error).detail);
    } finally {
      setSigningOut(false);
    }
  }, [refreshMatches, refreshStatus, signingOut, toast]);

  return { signingOut, signOut };
}

/**
 * "Find my recent matches": reads the recent Valve matches of the Steam client account
 * (Steam running, CS2 closed) and adds them without downloading any demo.
 */
export function useFindRecentMatches(): {
  finding: boolean;
  error: string | null;
  clearError: () => void;
  findRecent: () => Promise<void>;
} {
  const { refreshMatches, refreshStatus, refreshJobs } = useApp();
  const toast = useToast();
  const navigate = useNavigate();
  const [finding, setFinding] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const findRecent = useCallback(async () => {
    if (finding) return;
    setFinding(true);
    setError(null);
    try {
      const result = await api.findRecentMatches();
      const added = result.added ?? 0;
      const expired = result.expired ?? 0;
      const known = result.already_known ?? 0;
      if (added > 0) {
        const detail =
          expired > 0
            ? `${formatInt(expired)} demo ${expired === 1 ? 'link has' : 'links have'} expired — open the match to see details.`
            : 'Click a match and then Download demo.';
        toast.success(`${formatInt(added)} new ${added === 1 ? 'match' : 'matches'}`, detail);
        await Promise.allSettled([refreshMatches(), refreshStatus(), refreshJobs()]);
        const first = result.matches?.[0];
        if (first) navigate(`/partidas/${encodeURIComponent(first.id)}`);
      } else if (known > 0) {
        toast.info(
          'Your recent matches are already in the list',
          `${formatInt(known)} ${known === 1 ? 'match' : 'matches'} found on Steam — open one and click Download demo.`,
        );
        await Promise.allSettled([refreshMatches(), refreshStatus()]);
      } else {
        toast.info('Nothing new from Steam', 'No recent matches could be added to your list.');
        await Promise.allSettled([refreshMatches(), refreshStatus()]);
      }
    } catch (err) {
      const apiError = toApiError(err);
      setError(apiError.detail);
      toast.error('Could not find recent matches', apiError.detail);
    } finally {
      setFinding(false);
    }
  }, [finding, navigate, refreshJobs, refreshMatches, refreshStatus, toast]);

  const clearError = useCallback(() => setError(null), []);

  return { finding, error, clearError, findRecent };
}
