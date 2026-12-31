import { useEffect, useMemo } from 'react';
import { Link } from 'react-router-dom';
import { AlertIcon, QueueClockIcon } from '../components/Icons';
import { JobTypeIcon } from '../components/JobParts';
import { useApp } from '../context/AppContext';
import type { Job } from '../types';
import {
  clamp01,
  formatDateTime,
  formatInt,
  isActiveJob,
  jobStatusLabel,
  jobTypeLabel,
} from '../utils/format';

function JobRow({ job }: { job: Job }) {
  const pct = Math.round(clamp01(job.progress) * 100);
  const running = job.status === 'running';
  const active = isActiveJob(job);
  const detail = [job.subtitle, active ? job.message : null]
    .map((part) => (part ?? '').trim())
    .filter(Boolean)
    .join(' · ');

  return (
    <article className={`job-row${running ? ' running' : ''}${job.status === 'error' ? ' failed' : ''}`}>
      <div className="job-ic">
        <JobTypeIcon type={job.type} size={17} />
      </div>
      <div className="job-main">
        <div className="job-line1">
          <span className="job-type">{jobTypeLabel(job.type)}</span>
          <span className="job-title" title={job.title}>
            {job.title || `${jobTypeLabel(job.type)} #${job.id}`}
          </span>
          <span className={`jchip ${job.status}`}>
            <span className="jd" aria-hidden="true" />
            {jobStatusLabel(job.status)}
          </span>
        </div>

        {detail ? <div className="job-sub">{detail}</div> : null}

        {running ? (
          <div
            className="bar job-bar"
            role="progressbar"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={pct}
            aria-label={`Progress for ${job.title || jobTypeLabel(job.type)}`}
          >
            <i style={{ width: `${pct}%` }} />
          </div>
        ) : null}

        {job.status === 'error' ? (
          <div className="job-error" role="alert">
            <AlertIcon size={14} />
            <span>{job.error?.trim() || 'The job ended with an error, no further details.'}</span>
          </div>
        ) : null}

        <div className="job-times">
          {job.created_at ? <span>Created {formatDateTime(job.created_at, true)}</span> : null}
          {job.started_at && active ? <span>· Started {formatDateTime(job.started_at, true)}</span> : null}
          {job.finished_at ? <span>· Finished {formatDateTime(job.finished_at, true)}</span> : null}
        </div>
      </div>
      <div className="job-side">
        {running ? <span className="job-pct">{pct}%</span> : null}
        {job.match_id ? (
          <Link to={`/partidas/${encodeURIComponent(job.match_id)}`} className="btn sm ghost">
            View match
          </Link>
        ) : null}
      </div>
    </article>
  );
}

export function QueuePage() {
  const { jobs, runningJob, queuedCount, activeJobsCount, refreshJobs, refreshTick } = useApp();

  useEffect(() => {
    void refreshJobs();
  }, [refreshJobs, refreshTick]);

  const ordered = useMemo(() => {
    const list = [...jobs];
    if (runningJob && !list.some((job) => job.id === runningJob.id)) {
      list.unshift(runningJob);
    }
    // Running job stays pinned at the top; the rest keeps the backend order (newest first).
    return [...list.filter((job) => job.status === 'running'), ...list.filter((job) => job.status !== 'running')];
  }, [jobs, runningJob]);

  return (
    <div className="page-scroll">
      <div className="top">
        <h1>Render queue</h1>
        <span className="count" title="Active jobs (running + queued)">
          {formatInt(activeJobsCount)}
        </span>
        <span className="synced">
          {activeJobsCount > 0
            ? `${runningJob ? '1 running' : 'nothing running'} · ${formatInt(queuedCount)} queued · updating automatically`
            : 'no active jobs · recent history'}
        </span>
        <div className="grow" />
      </div>

      <div className="container">
        {ordered.length === 0 ? (
          <div className="empty-hero">
            <div className="empty-ic">
              <QueueClockIcon size={30} />
            </div>
            <h2>Nothing in the queue</h2>
            <p>
              Renders, demo downloads, analyses and tool installs show up here with real-time
              progress.
            </p>
            <div className="empty-actions">
              <Link to="/partidas" className="btn primary lg">
                Go to Matches
              </Link>
            </div>
          </div>
        ) : (
          <div className="jobs-list">
            {ordered.map((job) => (
              <JobRow key={job.id} job={job} />
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
