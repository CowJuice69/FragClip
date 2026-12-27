import type { ReactNode } from 'react';
import { AlertIcon, CloudOffIcon, RotateIcon } from './Icons';

export function Spinner({ size = 16, label }: { size?: number; label?: string }) {
  return (
    <span
      className="spinner"
      style={{ width: size, height: size }}
      role={label ? 'status' : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
    />
  );
}

interface OfflinePanelProps {
  message: string;
  onRetry: () => void;
  retrying?: boolean;
  title?: string;
}

/** Painel amigável quando o backend local não responde (substitui a página em branco). */
export function OfflinePanel({
  message,
  onRetry,
  retrying = false,
  title = 'Não foi possível falar com o servidor local',
}: OfflinePanelProps) {
  return (
    <div className="feedback-panel" role="alert">
      <div className="feedback-ic bad">
        <CloudOffIcon size={26} />
      </div>
      <h2>{title}</h2>
      <p>{message}</p>
      <p className="feedback-note">
        A API do FragClip roda em <code>http://127.0.0.1:8765</code>. Este site não inicia o servidor sozinho.
      </p>
      <button type="button" className="btn primary feedback-btn" onClick={onRetry} disabled={retrying}>
        <RotateIcon size={15} className={retrying ? 'spin' : undefined} />
        {retrying ? 'Tentando novamente…' : 'Tentar novamente'}
      </button>
    </div>
  );
}

/** Faixa fina exibida quando a conexão com o backend cai depois do carregamento inicial. */
export function ConnectionBanner({ onRetry }: { onRetry: () => void }) {
  return (
    <div className="conn-banner" role="alert">
      <AlertIcon size={15} />
      <span>
        Sem conexão com o servidor local. Tentando reconectar automaticamente…
      </span>
      <button type="button" className="btn sm" onClick={onRetry}>
        <RotateIcon size={13} />
        Tentar agora
      </button>
    </div>
  );
}

interface InlineErrorProps {
  title?: string;
  message: string;
  onRetry?: () => void;
  children?: ReactNode;
}

/** Mensagem de erro inline para estados de carregamento de página/painel. */
export function InlineError({ title = 'Não foi possível carregar', message, onRetry, children }: InlineErrorProps) {
  return (
    <div className="feedback-panel compact" role="alert">
      <div className="feedback-ic bad">
        <AlertIcon size={22} />
      </div>
      <h2>{title}</h2>
      <p>{message}</p>
      <div className="feedback-actions">
        {onRetry ? (
          <button type="button" className="btn" onClick={onRetry}>
            <RotateIcon size={14} />
            Tentar novamente
          </button>
        ) : null}
        {children}
      </div>
    </div>
  );
}
