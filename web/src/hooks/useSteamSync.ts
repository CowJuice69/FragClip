import { useCallback, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api, toApiError } from '../api';
import { useApp } from '../context/AppContext';
import { useToast } from '../context/ToastContext';
import { formatInt } from '../utils/format';

/**
 * "Sync Steam" action (POST /api/steam/sync).
 * Success → "N new matches" toast + refreshes lists/status.
 * 400 (missing credentials) → toast with the detail + navigate to /ajustes.
 */
export function useSteamSync(): { syncing: boolean; sync: () => Promise<void> } {
  const { refreshMatches, refreshStatus, refreshJobs } = useApp();
  const toast = useToast();
  const navigate = useNavigate();
  const [syncing, setSyncing] = useState(false);

  const sync = useCallback(async () => {
    if (syncing) return;
    setSyncing(true);
    try {
      const result = await api.syncSteam();
      const added = typeof result.added === 'number' ? result.added : 0;
      toast.success(
        `${formatInt(added)} ${added === 1 ? 'new match' : 'new matches'}`,
        added > 0
          ? 'Valve Matchmaking sync finished.'
          : 'Everything is up to date with Valve Matchmaking.',
      );
      await Promise.allSettled([refreshMatches(), refreshStatus(), refreshJobs()]);
    } catch (error) {
      const err = toApiError(error);
      toast.error('Could not sync with Steam', err.detail);
      // the backend stores which code stopped working (status.steam.error_field) for the badges
      void refreshStatus();
      if (err.status === 400) navigate('/ajustes');
    } finally {
      setSyncing(false);
    }
  }, [navigate, refreshJobs, refreshMatches, refreshStatus, syncing, toast]);

  return { syncing, sync };
}
