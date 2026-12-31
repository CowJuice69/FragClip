import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, api, toApiError } from '../api';
import type { UpdateStatus } from '../types';

export type UpdateAction = 'install' | 'cancel' | 'dismiss' | null;

export interface UseUpdate {
  status: UpdateStatus | null;
  loaded: boolean;
  checking: boolean;
  checkError: string | null;
  actionError: string | null;
  /** Machine code of the last refused action (e.g. "busy", "read_only", "source_checkout"). */
  actionErrorCode: string | null;
  action: UpdateAction;
  /** True while the backend is downloading / verifying / extracting the update. */
  working: boolean;
  refresh: () => Promise<UpdateStatus | null>;
  check: () => Promise<UpdateStatus | null>;
  install: () => Promise<UpdateStatus | null>;
  cancel: () => Promise<void>;
  dismiss: (version: string) => Promise<void>;
  clearActionError: () => void;
}

const WORKING_PHASES = new Set(['starting', 'downloading', 'verifying', 'extracting']);

export function isUpdateWorking(status: UpdateStatus | null): boolean {
  return Boolean(status && WORKING_PHASES.has(status.install.phase));
}

/** Polls /api/update: once on mount, then while a download is running and while restarting. */
export function useUpdate(): UseUpdate {
  const [status, setStatus] = useState<UpdateStatus | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [checking, setChecking] = useState(false);
  const [checkError, setCheckError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionErrorCode, setActionErrorCode] = useState<string | null>(null);
  const [action, setAction] = useState<UpdateAction>(null);
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const apply = useCallback((next: UpdateStatus | null | undefined) => {
    if (mounted.current && next) setStatus(next);
  }, []);

  const refresh = useCallback(async (): Promise<UpdateStatus | null> => {
    try {
      const next = await api.getUpdate();
      apply(next);
      return next;
    } catch {
      return null;
    } finally {
      if (mounted.current) setLoaded(true);
    }
  }, [apply]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const phase = status?.install.phase ?? null;
  const working = Boolean(phase && WORKING_PHASES.has(phase));
  const restarting = phase === 'restarting';

  useEffect(() => {
    if (!working && !restarting) return;
    const delay = working ? 600 : 1200;
    const timer = window.setInterval(() => {
      void refresh();
    }, delay);
    return () => window.clearInterval(timer);
  }, [working, restarting, refresh]);

  const check = useCallback(async (): Promise<UpdateStatus | null> => {
    if (checking) return null;
    setChecking(true);
    setCheckError(null);
    try {
      const next = await api.checkUpdate();
      apply(next);
      if (next.check && !next.check.ok) {
        setCheckError(next.check.error ?? 'Could not check for updates.');
      }
      return next;
    } catch (error) {
      setCheckError(toApiError(error).detail);
      return null;
    } finally {
      if (mounted.current) setChecking(false);
    }
  }, [apply, checking]);

  const install = useCallback(async (): Promise<UpdateStatus | null> => {
    if (action === 'install') return null;
    setAction('install');
    setActionError(null);
    setActionErrorCode(null);
    try {
      const next = await api.installUpdate();
      apply(next);
      return next;
    } catch (error) {
      const err = toApiError(error);
      const body = err.body as { update?: UpdateStatus; code?: string } | undefined;
      if (body?.update) apply(body.update);
      setActionError(err instanceof ApiError ? err.detail : 'The update could not be started.');
      setActionErrorCode(error instanceof ApiError ? error.code : null);
      return null;
    } finally {
      if (mounted.current) setAction(null);
    }
  }, [action, apply]);

  const cancel = useCallback(async (): Promise<void> => {
    setAction('cancel');
    setActionError(null);
    setActionErrorCode(null);
    try {
      apply(await api.cancelUpdate());
    } catch (error) {
      setActionError(toApiError(error).detail);
      setActionErrorCode(error instanceof ApiError ? error.code : null);
    } finally {
      if (mounted.current) setAction(null);
    }
  }, [apply]);

  const dismiss = useCallback(
    async (version: string): Promise<void> => {
      setAction('dismiss');
      setActionError(null);
      setActionErrorCode(null);
      try {
        apply(await api.dismissUpdate(version));
      } catch (error) {
        setActionError(toApiError(error).detail);
        setActionErrorCode(error instanceof ApiError ? error.code : null);
      } finally {
        if (mounted.current) setAction(null);
      }
    },
    [apply],
  );

  const clearActionError = useCallback(() => {
    setActionError(null);
    setActionErrorCode(null);
  }, []);

  return {
    status,
    loaded,
    checking,
    checkError,
    actionError,
    actionErrorCode,
    action,
    working,
    refresh,
    check,
    install,
    cancel,
    dismiss,
    clearActionError,
  };
}
