import { useCallback, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api, toApiError } from '../api';
import { useApp } from '../context/AppContext';
import { useToast } from '../context/ToastContext';
import { formatInt, matchTitle } from '../utils/format';

/**
 * "Import from CS2": reads CS2's `game/csgo/replays` folder (demos downloaded by
 * the game itself under Watch → Your Matches → Download) and imports the new ones.
 * Works without any Steam credentials.
 */
export function useCs2Import(): { importing: boolean; importFromCs2: () => Promise<void> } {
  const { refreshMatches, refreshJobs, refreshStatus, trackJobs } = useApp();
  const toast = useToast();
  const navigate = useNavigate();
  const [importing, setImporting] = useState(false);

  const importFromCs2 = useCallback(async () => {
    if (importing) return;
    setImporting(true);
    try {
      const replays = await api.getCs2Replays();
      if (!replays.dir_exists) {
        toast.info(
          'No CS2 replays folder found',
          replays.dir
            ? `Download a demo in-game (Watch → Your Matches → Download). The expected folder is ${replays.dir}.`
            : 'CS2 was not found on this PC. Install the game through Steam or upload a .dem file.',
        );
        return;
      }
      if (replays.demos.length === 0) {
        toast.info(
          'No demos in the CS2 folder',
          'In CS2, open Watch → Your Matches, pick the match and click Download. Then click Import from CS2 again.',
        );
        return;
      }
      const result = await api.importCs2Replays();
      const imported = result.imported ?? [];
      const jobs = imported.map((item) => item.job).filter((job): job is NonNullable<typeof job> => Boolean(job));
      if (jobs.length) trackJobs(jobs);
      if (imported.length > 0) {
        const first = imported[0].match;
        toast.success(
          `${formatInt(imported.length)} ${imported.length === 1 ? 'demo imported' : 'demos imported'}`,
          imported.length === 1
            ? `Analysis queued · ${matchTitle(first)}`
            : `Analysis queued for ${formatInt(imported.length)} CS2 matches.`,
        );
        await Promise.allSettled([refreshMatches(), refreshJobs(), refreshStatus()]);
        navigate(`/partidas/${encodeURIComponent(first.id)}`);
      } else if (result.skipped > 0) {
        toast.info(
          'Everything already imported',
          `${formatInt(result.skipped)} ${result.skipped === 1 ? 'demo from this folder is' : 'demos from this folder are'} already in your match list.`,
        );
      } else if (result.errors.length > 0) {
        toast.error('Could not import the demos', result.errors[0]);
      } else {
        toast.info('Nothing to import', 'No new demos were found in the CS2 folder.');
      }
    } catch (error) {
      toast.error('Could not import from CS2', toApiError(error).detail);
    } finally {
      setImporting(false);
    }
  }, [importing, navigate, refreshJobs, refreshMatches, refreshStatus, toast, trackJobs]);

  return { importing, importFromCs2 };
}
