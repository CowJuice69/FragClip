import { statusPillInfo } from '../utils/format';

export function StatusPill({ status, clipsCount }: { status: string; clipsCount: number }) {
  const info = statusPillInfo(status, clipsCount);
  return (
    <span className={`pill ${info.tone}`}>
      {info.dot ? <span className="d" aria-hidden="true" /> : null}
      {info.label}
    </span>
  );
}
