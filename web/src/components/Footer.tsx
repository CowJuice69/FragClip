import { useApp } from '../context/AppContext';
import { formatInt, shortGpuName, timeAgo } from '../utils/format';

export function Footer() {
  const { status } = useApp();
  const steam = status?.steam;
  const tools = status?.tools;
  const user = status?.user;
  const signedIn = Boolean(user?.signed_in && user.steamid);
  const fullSyncOn = Boolean(signedIn && steam?.configured && steam.steamid === user?.steamid);

  let steamText = 'checking…';
  if (status) {
    if (signedIn && !fullSyncOn) {
      steamText = 'signed in';
    } else if (!steam?.configured) {
      steamText = 'not configured';
    } else if (steam.error) {
      steamText = `last sync failed`;
    } else if (steam.last_sync_at) {
      steamText = `synced ${timeAgo(steam.last_sync_at)}`;
    } else {
      steamText = 'connected · waiting for sync';
    }
  }

  const demos = status?.stats?.demos ?? 0;
  const matches = status?.stats?.matches ?? 0;

  const agentOnline = tools?.agent?.online ?? false;
  const agentText = !status ? 'checking…' : agentOnline ? 'PC online' : 'offline';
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
        <b>Demos</b> · {formatInt(demos)} on the server · {formatInt(matches)}{' '}
        {matches === 1 ? 'match' : 'matches'}
      </span>
      <div className="r">
        <span>
          Agent <b className={status && !agentOnline ? 'bad' : undefined}>{agentText}</b>
        </span>
        <span>
          HLAE <b className={status && !hlaeOk ? 'bad' : undefined}>{status ? (hlaeOk ? 'ok' : 'pending') : '—'}</b>
        </span>
        <span>
          FFmpeg <b className={status && !ffmpegOk ? 'bad' : undefined}>{status ? (ffmpegOk ? 'ok' : 'pending') : '—'}</b>
        </span>
        <span title={tools?.gpu?.name ?? undefined}>
          GPU <b>{gpuName}</b>
        </span>
      </div>
    </footer>
  );
}
