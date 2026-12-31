import { useCallback, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api, toApiError } from '../api';
import { useApp } from '../context/AppContext';
import { useToast } from '../context/ToastContext';
import { matchTitle } from '../utils/format';

const MAX_UPLOAD_BYTES = 500 * 1024 * 1024; // ~500 MB (contract)
const ALLOWED_SUFFIXES = ['.dem', '.dem.gz', '.dem.bz2', '.dem.zst', '.gz', '.bz2', '.zst'];

/**
 * Uploads a demo file (POST /api/matches/upload, multipart `file`).
 * Creates a new match and navigates to it; analysis is queued by the backend.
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
        toast.error('Unsupported format', 'Upload a .dem, .dem.gz, .dem.bz2 or .dem.zst file.');
        return false;
      }
      if (file.size > MAX_UPLOAD_BYTES) {
        toast.error('File too large', 'The demo upload limit is about 500 MB.');
        return false;
      }
      setUploading(true);
      try {
        const result = await api.uploadDemo(file);
        if (result.job) trackJobs([result.job]);
        toast.success('Demo uploaded', `Analysis queued · ${matchTitle(result.match)}`);
        await refreshMatches();
        void refreshJobs();
        void refreshStatus();
        if (result.match?.id) {
          navigate(`/partidas/${encodeURIComponent(result.match.id)}`);
        }
        return true;
      } catch (error) {
        toast.error('Could not upload the demo', toApiError(error).detail);
        return false;
      } finally {
        setUploading(false);
      }
    },
    [navigate, refreshJobs, refreshMatches, refreshStatus, toast, trackJobs, uploading],
  );

  return { uploading, upload };
}
