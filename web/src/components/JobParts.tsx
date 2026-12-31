import type { Job } from '../types';
import { clamp01, jobDetailLine, jobRunningVerb, plural } from '../utils/format';
import { DownloadIcon, FilmIcon, QueueClockIcon, ScanIcon, WrenchIcon } from './Icons';

export function JobTypeIcon({ type, size = 15 }: { type: Job['type']; size?: number }) {
  switch (type) {
    case 'render':
      return <FilmIcon size={size} />;
    case 'download':
      return <DownloadIcon size={size} />;
    case 'analyze':
      return <ScanIcon size={size} />;
    case 'tools_install':
      return <WrenchIcon size={size} />;
    default:
      return <QueueClockIcon size={size} />;
  }
}

interface JobProgressProps {
  job: Job;
  /** Optional text before the title (e.g. "Analyzing"). */
  verb?: string;
  compact?: boolean;
}

/** Inline progress card for a specific job (analysis, download, install). */
export function JobProgress({ job, verb, compact = false }: JobProgressProps) {
  const pct = Math.round(clamp01(job.progress) * 100);
  const detail = jobDetailLine(job);
  const prefix = verb ?? jobRunningVerb(job.type);
  return (
    <div className={`queue job-inline${compact ? ' compact' : ''}`} role="status" aria-live="polite">
      <div className="qicon">
        <JobTypeIcon type={job.type} size={15} />
      </div>
      <div className="qi">
        <div className="qt">
          {prefix} · {job.title}
          {job.status === 'queued' ? ' (queued)' : ''}
        </div>
        {detail ? <div className="qs">{detail}</div> : null}
        <div
          className="bar"
          role="progressbar"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={pct}
          aria-label="Progress"
        >
          <i style={{ width: `${pct}%` }} />
        </div>
      </div>
      <div className="qpct">{pct}%</div>
    </div>
  );
}

/** Global progress card (shown above the action bar in Matches). */
export function JobQueueCard({ running, queued }: { running: Job | null; queued: number }) {
  if (!running) {
    if (queued <= 0) return null;
    return (
      <div className="queue idle" role="status" aria-live="polite">
        <div className="qicon">
          <QueueClockIcon size={15} />
        </div>
        <div className="qi">
          <div className="qt">Queued · {plural(queued, 'job', 'jobs')}</div>
          <div className="qs">Waiting for its turn…</div>
        </div>
      </div>
    );
  }

  const pct = Math.round(clamp01(running.progress) * 100);
  const detail = jobDetailLine(running);
  return (
    <div className="queue" role="status" aria-live="polite">
      <div className="qicon">
        {running.type === 'render' ? <QueueClockIcon size={15} /> : <JobTypeIcon type={running.type} size={15} />}
      </div>
      <div className="qi">
        <div className="qt">
          {jobRunningVerb(running.type)} · {running.title}
        </div>
        {detail ? <div className="qs">{detail}</div> : null}
        <div
          className="bar"
          role="progressbar"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={pct}
          aria-label="Running job progress"
        >
          <i style={{ width: `${pct}%` }} />
        </div>
      </div>
      <div className="qpct">{pct}%</div>
      {queued > 0 ? <div className="qmore">+{queued} queued</div> : null}
    </div>
  );
}
