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
 * "Paste share code": adds a Valve match by its CSGO-… code
 * (Watch → Your Matches → copy link). No API key or Auth Code needed;
 * the demo is downloaded later through the Game Coordinator using the running local Steam.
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
      setError('Paste a match share code (CSGO-XXXXX-XXXXX-XXXXX-XXXXX-XXXXX).');
      return;
    }
    if (!/CSGO/i.test(value)) {
      setError('The share code starts with CSGO- and has 5 blocks of 5 characters.');
      return;
    }
    setError(null);
    setSubmitting(true);
    try {
      const result = await api.addMatchByCode(value);
      toast.success('Match added', `${matchTitle(result.match)} · now click Download demo.`);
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
    <Modal title="Paste share code" onClose={onClose} size="sm" labelledBy="share-code-title">
      <div className="modal-head">
        <h3 id="share-code-title">Add match by share code</h3>
        <button type="button" className="icon-btn" onClick={onClose} aria-label="Close">
          <CloseIcon size={16} />
        </button>
      </div>

      <form className="modal-body" onSubmit={(event) => void handleSubmit(event)} noValidate>
        <p className="modal-text">
          In CS2, open <b>Watch → Your Matches</b>, pick the match and copy the <b>share code</b> (or paste the whole
          share link).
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
              Steam sign-in is optional; FragClip never sees your password. After adding, click <b>Download demo</b> with
              Steam running and CS2 closed: FragClip resolves the link through the Game Coordinator. The demo link expires
              after about 1 month.
            </span>
          </div>
        )}
        <div className="modal-actions">
          <button type="button" className="btn ghost" onClick={onClose} disabled={submitting}>
            Cancel
          </button>
          <button type="submit" className="btn primary" disabled={submitting}>
            {submitting ? <Spinner size={14} /> : <PlayIcon size={14} />}
            {submitting ? 'Adding…' : 'Add match'}
          </button>
        </div>
      </form>
    </Modal>
  );
}
