import { useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { api, toApiError } from '../../api';
import { Spinner } from '../../components/Feedback';
import { CloseIcon, InfoIcon, PlayIcon } from '../../components/Icons';
import { Modal } from '../../components/Modal';
import { useApp } from '../../context/AppContext';
import { useToast } from '../../context/ToastContext';
import { matchTitle } from '../../utils/format';

interface ShareCodeModalProps {
  onClose: () => void;
}

/**
 * "Colar share code": adiciona uma partida da Valve pelo código CSGO-…
 * (Watch → Your Matches → copiar link). Não precisa de API key nem Auth Code;
 * a demo é baixada depois pelo Game Coordinator usando a Steam local aberta.
 */
export function ShareCodeModal({ onClose }: ShareCodeModalProps) {
  const { refreshMatches, refreshStatus } = useApp();
  const toast = useToast();
  const navigate = useNavigate();
  const [code, setCode] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const value = code.trim();
    if (!value) {
      setError('Cole um share code de partida (CSGO-XXXXX-XXXXX-XXXXX-XXXXX-XXXXX).');
      return;
    }
    if (!/CSGO/i.test(value)) {
      setError('O share code começa com CSGO- e tem 5 blocos de 5 caracteres.');
      return;
    }
    setError(null);
    setSubmitting(true);
    try {
      const result = await api.addMatchByCode(value);
      toast.success('Partida adicionada', `${matchTitle(result.match)} · agora clique em Baixar demo.`);
      await Promise.allSettled([refreshMatches(), refreshStatus()]);
      onClose();
      navigate(`/partidas/${encodeURIComponent(result.match.id)}`);
    } catch (err) {
      setError(toApiError(err).detail);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Modal title="Colar share code" onClose={onClose} size="sm" labelledBy="share-code-title">
      <div className="modal-head">
        <h3 id="share-code-title">Adicionar partida por share code</h3>
        <button type="button" className="icon-btn" onClick={onClose} aria-label="Fechar">
          <CloseIcon size={16} />
        </button>
      </div>

      <form className="modal-body" onSubmit={(event) => void handleSubmit(event)} noValidate>
        <p className="modal-text">
          No CS2, abra <b>Watch → Your Matches</b>, escolha a partida e copie o <b>share code</b> (ou cole o link de
          compartilhamento inteiro).
        </p>
        <label className="field">
          <span className="field-label">Share code</span>
          <input
            className="input"
            type="text"
            placeholder="CSGO-XXXXX-XXXXX-XXXXX-XXXXX-XXXXX"
            value={code}
            onChange={(event) => {
              setCode(event.target.value);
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
          <div className="modal-note">
            <InfoIcon size={15} />
            <span>
              Não precisa de login nem de credenciais Steam. Depois de adicionar, clique em <b>Baixar demo</b> com a
              Steam aberta e o CS2 fechado: o FragClip resolve o link pelo Game Coordinator. O link da demo expira em
              cerca de 1 mês.
            </span>
          </div>
        )}
        <div className="modal-actions">
          <button type="button" className="btn ghost" onClick={onClose} disabled={submitting}>
            Cancelar
          </button>
          <button type="submit" className="btn primary" disabled={submitting}>
            {submitting ? <Spinner size={14} /> : <PlayIcon size={14} />}
            {submitting ? 'Adicionando…' : 'Adicionar partida'}
          </button>
        </div>
      </form>
    </Modal>
  );
}
