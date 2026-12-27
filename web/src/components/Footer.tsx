import { useApp } from '../context/AppContext';
import { formatInt, shortGpuName, timeAgo } from '../utils/format';

export function Footer() {
  const { status } = useApp();
  const steam = status?.steam;
  const tools = status?.tools;

  let steamText = 'verificando…';
  if (status) {
    if (!steam?.configured) {
      steamText = 'não configurada';
    } else if (steam.error) {
      steamText = `erro na última sincronização`;
    } else if (steam.last_sync_at) {
      steamText = `sincronizado ${timeAgo(steam.last_sync_at)}`;
    } else {
      steamText = 'conectada · aguardando sincronização';
    }
  }

  const demos = status?.stats?.demos ?? 0;
  const matches = status?.stats?.matches ?? 0;

  const agentOnline = tools?.agent?.online ?? false;
  const agentText = !status ? 'verificando…' : agentOnline ? 'PC online' : 'offline';
  const hlaeOk = Boolean(tools?.hlae?.ok);
  const ffmpegOk = Boolean(tools?.ffmpeg?.ok);
  const gpuName = shortGpuName(tools?.gpu?.name);
  const steamTitle = steam?.error ?? undefined;

  return (
    <footer className="foot">
      <span className="foot-item" title={steamTitle}>
        <b>Steam</b> · {steamText}
      </span>
      <span className="foot-item">
        <b>Demos</b> · {formatInt(demos)} no servidor · {formatInt(matches)}{' '}
        {matches === 1 ? 'partida' : 'partidas'}
      </span>
      <div className="r">
        <span>
          Agente <b className={status && !agentOnline ? 'bad' : undefined}>{agentText}</b>
        </span>
        <span>
          HLAE <b className={status && !hlaeOk ? 'bad' : undefined}>{status ? (hlaeOk ? 'ok' : 'pendente') : '—'}</b>
        </span>
        <span>
          FFmpeg <b className={status && !ffmpegOk ? 'bad' : undefined}>{status ? (ffmpegOk ? 'ok' : 'pendente') : '—'}</b>
        </span>
        <span title={tools?.gpu?.name ?? undefined}>
          GPU <b>{gpuName}</b>
        </span>
      </div>
    </footer>
  );
}
