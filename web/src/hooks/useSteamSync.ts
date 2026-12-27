import { useCallback, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api, toApiError } from '../api';
import { useApp } from '../context/AppContext';
import { useToast } from '../context/ToastContext';
import { formatInt } from '../utils/format';

/**
 * Ação "Sincronizar Steam" (POST /api/steam/sync).
 * Sucesso → toast "N partidas novas" + atualiza listas/status.
 * 400 (credenciais ausentes) → toast com o detail + navega para /ajustes.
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
        `${formatInt(added)} ${added === 1 ? 'partida nova' : 'partidas novas'}`,
        added > 0
          ? 'Sincronização com a Valve Matchmaking concluída.'
          : 'Tudo em dia com a Valve Matchmaking.',
      );
      await Promise.allSettled([refreshMatches(), refreshStatus(), refreshJobs()]);
    } catch (error) {
      const err = toApiError(error);
      toast.error('Não foi possível sincronizar com a Steam', err.detail);
      if (err.status === 400) navigate('/ajustes');
    } finally {
      setSyncing(false);
    }
  }, [navigate, refreshJobs, refreshMatches, refreshStatus, syncing, toast]);

  return { syncing, sync };
}
