import { useCallback, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api, toApiError } from '../api';
import { useApp } from '../context/AppContext';
import { useToast } from '../context/ToastContext';
import { formatInt, matchTitle } from '../utils/format';

/**
 * "Importar do CS2": lê a pasta `game/csgo/replays` do CS2 (demos baixadas pelo
 * próprio jogo em Watch → Your Matches → Download) e importa as novas.
 * Funciona sem nenhuma credencial Steam.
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
          'Nenhuma pasta de replays do CS2 encontrada',
          replays.dir
            ? `Baixe uma demo pelo jogo (Watch → Your Matches → Download). A pasta esperada é ${replays.dir}.`
            : 'O CS2 não foi encontrado neste PC. Instale o jogo pela Steam ou envie um arquivo .dem.',
        );
        return;
      }
      if (replays.demos.length === 0) {
        toast.info(
          'Nenhuma demo na pasta do CS2',
          'No CS2, abra Watch → Your Matches, escolha a partida e clique em Download. Depois clique em Importar do CS2 de novo.',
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
          `${formatInt(imported.length)} ${imported.length === 1 ? 'demo importada' : 'demos importadas'}`,
          imported.length === 1
            ? `Análise na fila · ${matchTitle(first)}`
            : `Análise na fila para ${formatInt(imported.length)} partidas do CS2.`,
        );
        await Promise.allSettled([refreshMatches(), refreshJobs(), refreshStatus()]);
        navigate(`/partidas/${encodeURIComponent(first.id)}`);
      } else if (result.skipped > 0) {
        toast.info(
          'Tudo já importado',
          `${formatInt(result.skipped)} ${result.skipped === 1 ? 'demo desta pasta já está' : 'demos desta pasta já estão'} na sua lista de partidas.`,
        );
      } else if (result.errors.length > 0) {
        toast.error('Não foi possível importar as demos', result.errors[0]);
      } else {
        toast.info('Nada para importar', 'Nenhuma demo nova foi encontrada na pasta do CS2.');
      }
    } catch (error) {
      toast.error('Não foi possível importar do CS2', toApiError(error).detail);
    } finally {
      setImporting(false);
    }
  }, [importing, navigate, refreshJobs, refreshMatches, refreshStatus, toast, trackJobs]);

  return { importing, importFromCs2 };
}
