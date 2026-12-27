import { useCallback, useEffect, useRef, useState } from 'react';
import { api, toApiError, type ApiError } from '../api';
import type { MatchDetail } from '../types';

interface DetailState {
  id: string | null;
  detail: MatchDetail | null;
  loading: boolean;
  error: ApiError | null;
}

export interface MatchDetailHandle {
  detail: MatchDetail | null;
  loading: boolean;
  error: ApiError | null;
  reload: () => void;
}

/**
 * Carrega `GET /api/matches/{id}` sempre que o id ou o `tick` (jobs concluídos) mudam.
 * Mantém o detalhe anterior visível durante um refresh do mesmo id (sem flicker) e
 * nunca devolve detalhe de outra partida depois de trocar de id.
 */
export function useMatchDetail(id: string | undefined, tick: number): MatchDetailHandle {
  const [state, setState] = useState<DetailState>({
    id: null,
    detail: null,
    loading: false,
    error: null,
  });
  const requestRef = useRef(0);

  const load = useCallback(async (matchId: string) => {
    const requestId = ++requestRef.current;
    setState((prev) => ({
      id: matchId,
      detail: prev.id === matchId ? prev.detail : null,
      loading: true,
      error: null,
    }));
    try {
      const detail = await api.getMatch(matchId);
      if (requestId !== requestRef.current) return;
      setState({ id: matchId, detail, loading: false, error: null });
    } catch (error) {
      if (requestId !== requestRef.current) return;
      const apiError = toApiError(error);
      setState((prev) => ({
        id: matchId,
        detail: prev.id === matchId ? prev.detail : null,
        loading: false,
        error: apiError,
      }));
    }
  }, []);

  useEffect(() => {
    if (!id) {
      requestRef.current += 1;
      setState({ id: null, detail: null, loading: false, error: null });
      return;
    }
    void load(id);
  }, [id, tick, load]);

  const reload = useCallback(() => {
    if (id) void load(id);
  }, [id, load]);

  const current = state.id === id;
  return {
    detail: current ? state.detail : null,
    loading: current ? state.loading : Boolean(id),
    error: current ? state.error : null,
    reload,
  };
}
