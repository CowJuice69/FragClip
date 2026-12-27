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
            aria-label={`Progresso de ${job.title || jobTypeLabel(job.type)}`}
          >
            <i style={{ width: `${pct}%` }} />
          </div>
        ) : null}

        {job.status === 'error' ? (
          <div className="job-error" role="alert">
            <AlertIcon size={14} />
            <span>{job.error?.trim() || 'O job terminou com erro, sem detalhes adicionais.'}</span>
          </div>
        ) : null}

        <div className="job-times">
          {job.created_at ? <span>Criado em {formatDateTime(job.created_at, true)}</span> : null}
          {job.started_at && active ? <span>· Iniciado em {formatDateTime(job.started_at, true)}</span> : null}
          {job.finished_at ? <span>· Finalizado em {formatDateTime(job.finished_at, true)}</span> : null}
        </div>
      </div>
      <div className="job-side">
        {running ? <span className="job-pct">{pct}%</span> : null}
        {job.match_id ? (
          <Link to={`/partidas/${encodeURIComponent(job.match_id)}`} className="btn sm ghost">
            Ver partida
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
    // Job em execução fica fixado no topo; o resto mantém a ordem do backend (mais recentes primeiro).
    return [...list.filter((job) => job.status === 'running'), ...list.filter((job) => job.status !== 'running')];
  }, [jobs, runningJob]);

  return (
    <div className="page-scroll">
      <div className="top">
        <h1>Fila de render</h1>
        <span className="count" title="Jobs ativos (executando + na fila)">
          {formatInt(activeJobsCount)}
        </span>
        <span className="synced">
          {activeJobsCount > 0
            ? `${runningJob ? '1 executando' : 'nada executando'} · ${formatInt(queuedCount)} na fila · atualizando automaticamente`
            : 'nenhum job ativo · histórico recente'}
        </span>
        <div className="grow" />
      </div>

      <div className="container">
        {ordered.length === 0 ? (
          <div className="empty-hero">
            <div className="empty-ic">
              <QueueClockIcon size={30} />
            </div>
            <h2>Nada na fila</h2>
            <p>
              Renders, downloads de demo, análises e instalações de ferramentas aparecem aqui com o progresso em tempo
              real.
            </p>
            <div className="empty-actions">
              <Link to="/partidas" className="btn primary lg">
                Ir para Partidas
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
