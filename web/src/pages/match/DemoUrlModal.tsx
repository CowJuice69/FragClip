import { useRef, useState, type FormEvent } from 'react';
import { Spinner } from '../../components/Feedback';
import { CloseIcon, DownloadIcon, InfoIcon, UploadIcon } from '../../components/Icons';
import { Modal } from '../../components/Modal';

interface DemoUrlModalProps {
  matchName: string;
  /** Mensagem vinda do backend (ex.: 422 needs_url ou 409 expirada). */
  message: string | null;
  submitting: boolean;
  uploading: boolean;
  onClose: () => void;
  onSubmitUrl: (url: string) => Promise<boolean>;
  onUploadFile: (file: File) => Promise<boolean>;
}

const ALLOWED_SUFFIXES = ['.dem', '.dem.gz', '.dem.bz2', '.dem.zst', '.gz', '.bz2', '.zst'];

export function DemoUrlModal({
  matchName,
  message,
  submitting,
  uploading,
  onClose,
  onSubmitUrl,
  onUploadFile,
}: DemoUrlModalProps) {
  const [url, setUrl] = useState('');
  const [error, setError] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const value = url.trim();
    if (!value) {
      setError('Cole a URL direta do arquivo da demo.');
      return;
    }
    let parsed: URL;
    try {
      parsed = new URL(value);
    } catch {
      setError('Informe uma URL válida, começando por http:// ou https://.');
      return;
    }
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
      setError('A URL precisa começar por http:// ou https://.');
      return;
    }
    setError(null);
    await onSubmitUrl(value);
  };

  const handleFile = async (file: File | null) => {
    if (!file) return;
    const lower = file.name.toLowerCase();
    if (!ALLOWED_SUFFIXES.some((suffix) => lower.endsWith(suffix))) {
      setError('Arquivo não aceito. Use .dem, .dem.gz, .dem.bz2 ou .dem.zst.');
      return;
    }
    setError(null);
    await onUploadFile(file);
  };

  return (
    <Modal title="Baixar demo por URL" onClose={onClose} size="sm" labelledBy="demo-url-title">
      <div className="modal-head">
        <h3 id="demo-url-title">Baixar demo por URL</h3>
        <button type="button" className="icon-btn" onClick={onClose} aria-label="Fechar">
          <CloseIcon size={16} />
        </button>
      </div>

      <form className="modal-body" onSubmit={(event) => void handleSubmit(event)} noValidate>
        {message ? (
          <div className="modal-note" role="status">
            <InfoIcon size={15} />
            <span>{message}</span>
          </div>
        ) : null}
        <p className="modal-text">
          {message
            ? 'Para continuar, cole abaixo a URL direta do arquivo da demo de '
            : 'Cole a URL direta do arquivo da demo de '}
          <b>{matchName}</b> (link da Valve ou de outro servidor).
        </p>
        <label className="field">
          <span className="field-label">URL do arquivo .dem</span>
          <input
            className="input"
            type="url"
            inputMode="url"
            placeholder="https://…/partida.dem.bz2"
            value={url}
            onChange={(event) => {
              setUrl(event.target.value);
              if (error) setError(null);
            }}
            data-autofocus
            spellCheck={false}
            autoComplete="off"
          />
        </label>
        {error ? (
          <p className="error-text" role="alert">
            {error}
          </p>
        ) : (
          <p className="hint">
            Aceita arquivos <code>.dem</code>, <code>.dem.gz</code>, <code>.dem.bz2</code> ou <code>.dem.zst</code>.
          </p>
        )}
        <div className="modal-actions">
          <button type="button" className="btn ghost" onClick={onClose} disabled={submitting}>
            Cancelar
          </button>
          <button type="submit" className="btn primary" disabled={submitting || uploading}>
            {submitting ? <Spinner size={14} /> : <DownloadIcon size={15} />}
            {submitting ? 'Baixando…' : 'Baixar demo'}
          </button>
        </div>
      </form>

      <div className="modal-divider">
        <span>ou envie o arquivo</span>
      </div>

      <div className="modal-body modal-upload">
        <p className="modal-text">
          Tem a demo salva no PC? Envie o arquivo <code>.dem</code> (até ~500 MB). O envio cria uma nova partida na
          lista, com análise automática.
        </p>
        <button
          type="button"
          className="btn"
          onClick={() => fileRef.current?.click()}
          disabled={uploading || submitting}
        >
          {uploading ? <Spinner size={14} /> : <UploadIcon size={15} />}
          {uploading ? 'Enviando…' : 'Enviar arquivo .dem'}
        </button>
        <input
          ref={fileRef}
          type="file"
          accept=".dem,.gz,.bz2,.zst"
          hidden
          onChange={(event) => {
            const file = event.target.files?.[0] ?? null;
            event.target.value = '';
            void handleFile(file);
          }}
        />
      </div>
    </Modal>
  );
}
