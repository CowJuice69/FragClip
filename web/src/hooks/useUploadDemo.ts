import { useCallback, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api, toApiError } from '../api';
import { useApp } from '../context/AppContext';
import { useToast } from '../context/ToastContext';
import { matchTitle } from '../utils/format';

const MAX_UPLOAD_BYTES = 500 * 1024 * 1024; // ~500 MB (contrato)
const ALLOWED_SUFFIXES = ['.dem', '.dem.gz', '.dem.bz2', '.dem.zst', '.gz', '.bz2', '.zst'];

/**
 * Envia um arquivo de demo (POST /api/matches/upload, multipart `file`).
 * Cria uma nova partida e navega para ela; a análise é enfileirada pelo backend.
 */
export function useUploadDemo(): { uploading: boolean; upload: (file: File) => Promise<boolean> } {
  const { refreshMatches, refreshJobs, refreshStatus, trackJobs } = useApp();
  const toast = useToast();
  const navigate = useNavigate();
  const [uploading, setUploading] = useState(false);

  const upload = useCallback(
    async (file: File): Promise<boolean> => {
      if (uploading) return false;
      const lower = file.name.toLowerCase();
      if (!ALLOWED_SUFFIXES.some((suffix) => lower.endsWith(suffix))) {
        toast.error('Formato não aceito', 'Envie um arquivo .dem, .dem.gz, .dem.bz2 ou .dem.zst.');
        return false;
      }
      if (file.size > MAX_UPLOAD_BYTES) {
        toast.error('Arquivo muito grande', 'O limite para envio de demo é de aproximadamente 500 MB.');
        return false;
      }
      setUploading(true);
      try {
        const result = await api.uploadDemo(file);
        if (result.job) trackJobs([result.job]);
        toast.success('Demo enviada', `Análise na fila · ${matchTitle(result.match)}`);
        await refreshMatches();
        void refreshJobs();
        void refreshStatus();
        if (result.match?.id) {
          navigate(`/partidas/${encodeURIComponent(result.match.id)}`);
        }
        return true;
      } catch (error) {
        toast.error('Não foi possível enviar a demo', toApiError(error).detail);
        return false;
      } finally {
        setUploading(false);
      }
    },
    [navigate, refreshJobs, refreshMatches, refreshStatus, toast, trackJobs, uploading],
  );

  return { uploading, upload };
}
