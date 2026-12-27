import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { api, toApiError } from '../api';
import { Spinner } from '../components/Feedback';
import { ClapperIcon, CloseIcon, ExternalIcon, PlayIcon, RotateIcon, TrashIcon } from '../components/Icons';
import { MapIcon } from '../components/MapArt';
import { Modal } from '../components/Modal';
import { useApp } from '../context/AppContext';
import { useToast } from '../context/ToastContext';
import type { Clip } from '../types';
import {
  formatBytes,
  formatDuration,
  formatInt,
  formatMatchDate,
  prettyMapName,
  rankClass,
  tagClass,
} from '../utils/format';

function clipMapName(clip: Clip): string {
  const name = (clip.map_name ?? '').trim();
  if (name) return name;
  const pretty = prettyMapName(clip.map);
  if (pretty) return pretty;
  return 'Mapa desconhecido';
}

function ClipModal({ clip, onClose }: { clip: Clip; onClose: () => void }) {
  const { presets, refreshLibrary, refreshMatches, refreshStatus } = useApp();
  const toast = useToast();
  const [confirming, setConfirming] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [videoFailed, setVideoFailed] = useState(false);

  useEffect(() => {
    setConfirming(false);
    setDeleting(false);
    setVideoFailed(false);
  }, [clip.id]);

  const presetName = presets.find((preset) => preset.id === clip.preset)?.name ?? clip.preset ?? '—';
  const resolutionLabel = clip.resolution ?? '—';
  const mapName = clipMapName(clip);
  const tags = Array.isArray(clip.tags) ? clip.tags : [];
  const title = clip.title?.trim() || 'Clipe sem título';
  const player = clip.player_name?.trim() || '—';

  const handleDelete = async () => {
    if (deleting) return;
    setDeleting(true);
    try {
      await api.deleteClip(clip.id);
      toast.success('Clipe excluído', title);
      onClose();
      await Promise.allSettled([refreshLibrary(), refreshMatches(), refreshStatus()]);
    } catch (error) {
      toast.error('Não foi possível excluir o clipe', toApiError(error).detail);
      setDeleting(false);
    }
  };

  return (
    <Modal title={title} onClose={onClose} size="lg" labelledBy="clip-modal-title">
      <div className="modal-head">
        <div className="clip-modal-heading">
          <h3 id="clip-modal-title" className="clip-modal-title">
            {title}
          </h3>
          <div className="clip-modal-meta">
            <span>{mapName}</span>
            <span>POV {player}</span>
            <span>{presetName}</span>
            <span>{resolutionLabel}</span>
            <span>{formatDuration(clip.duration_s)}</span>
            <span>{formatBytes(clip.size_bytes)}</span>
          </div>
        </div>
        <button type="button" className="icon-btn" onClick={onClose} aria-label="Fechar" data-autofocus>
          <CloseIcon size={16} />
        </button>
      </div>

      <div className="clip-player">
        {videoFailed ? (
          <div className="clip-video-error" role="alert">
            Não foi possível carregar o vídeo deste clipe.
          </div>
        ) : (
          <video
            key={clip.id}
            src={clip.url}
            poster={clip.thumb_url || undefined}
            controls
            autoPlay
            playsInline
            onError={() => setVideoFailed(true)}
          />
        )}
      </div>

      <div className="clip-modal-body">
        {tags.length > 0 ? (
          <div className="tags clip-modal-tags">
            {tags.map((tag, index) => (
              <span key={`${tag}-${index}`} className={`tag${tagClass(tag) ? ` ${tagClass(tag)}` : ''}`}>
                {tag}
              </span>
            ))}
          </div>
        ) : null}
        <div className="modal-foot">
          <a className="btn" href={clip.url} target="_blank" rel="noreferrer">
            <ExternalIcon size={15} />
            Abrir em nova aba
          </a>
          <div className="grow" />
          {confirming ? (
            <>
              <span className="confirm-text">Excluir este clipe?</span>
              <button
                type="button"
                className="btn ghost"
                onClick={() => setConfirming(false)}
                disabled={deleting}
              >
                Cancelar
              </button>
              <button type="button" className="btn danger" onClick={() => void handleDelete()} disabled={deleting}>
                {deleting ? <Spinner size={14} /> : <TrashIcon size={15} />}
                {deleting ? 'Excluindo…' : 'Confirmar exclusão'}
              </button>
            </>
          ) : (
            <button type="button" className="btn danger-ghost" onClick={() => setConfirming(true)}>
              <TrashIcon size={15} />
              Excluir
            </button>
          )}
        </div>
      </div>
    </Modal>
  );
}

export function LibraryPage() {
  const { clips, clipsLoaded, refreshLibrary, presets } = useApp();
  const [openId, setOpenId] = useState<string | null>(null);
  const [failedThumbs, setFailedThumbs] = useState<Set<string>>(() => new Set());
  const [refreshing, setRefreshing] = useState(false);

  useEffect(() => {
    void refreshLibrary();
  }, [refreshLibrary]);

  const ordered = useMemo(
    () =>
      [...clips].sort((a, b) => {
        const ta = a.created_at ? new Date(a.created_at).getTime() : 0;
        const tb = b.created_at ? new Date(b.created_at).getTime() : 0;
        return tb - ta;
      }),
    [clips],
  );

  const openClip = openId ? ordered.find((clip) => clip.id === openId) ?? null : null;

  const handleRefresh = useCallback(async () => {
    setRefreshing(true);
    await refreshLibrary();
    setRefreshing(false);
  }, [refreshLibrary]);

  const markThumbFailed = (clipId: string) => {
    setFailedThumbs((prev) => {
      if (prev.has(clipId)) return prev;
      const next = new Set(prev);
      next.add(clipId);
      return next;
    });
  };

  let content;
  if (!clipsLoaded) {
    content = (
      <div className="boot-inline">
        <Spinner size={22} label="Carregando biblioteca" />
        <span>Carregando biblioteca…</span>
      </div>
    );
  } else if (ordered.length === 0) {
    content = (
      <div className="empty-hero">
        <div className="empty-ic">
          <ClapperIcon size={30} />
        </div>
        <h2>Nenhum clipe na biblioteca ainda</h2>
        <p>
          Escolha os melhores momentos de uma partida na página <b>Partidas</b> e clique em{' '}
          <b>Gerar highlights</b>. Os clipes renderizados aparecem aqui, prontos para assistir e baixar.
        </p>
        <div className="empty-actions">
          <Link to="/partidas" className="btn primary lg">
            <PlayIcon size={15} />
            Ir para Partidas
          </Link>
        </div>
      </div>
    );
  } else {
    content = (
      <div className="clip-grid">
        {ordered.map((clip) => {
          const title = clip.title?.trim() || 'Clipe sem título';
          const mapName = clipMapName(clip);
          const tags = Array.isArray(clip.tags) ? clip.tags : [];
          const presetName = presets.find((preset) => preset.id === clip.preset)?.name ?? clip.preset ?? '—';
          const showThumb = Boolean(clip.thumb_url) && !failedThumbs.has(clip.id);
          return (
            <button
              key={clip.id}
              type="button"
              className="clip-card"
              onClick={() => setOpenId(clip.id)}
              aria-label={`Assistir ${title}`}
            >
              <span className="clip-thumb">
                {showThumb ? (
                  <img
                    src={clip.thumb_url ?? ''}
                    alt=""
                    loading="lazy"
                    draggable={false}
                    onError={() => markThumbFailed(clip.id)}
                  />
                ) : (
                  <span className="clip-thumb-fallback">
                    <MapIcon mapKey={clip.map} mapName={mapName} size={34} />
                    <span>{mapName}</span>
                  </span>
                )}
                <span className="clip-play" aria-hidden="true">
                  <PlayIcon size={22} />
                </span>
                {clip.score !== null && clip.score !== undefined ? (
                  <span className={`clip-score ${rankClass(clip.score)}`}>{formatInt(Math.round(clip.score))}</span>
                ) : null}
                {clip.duration_s !== null && clip.duration_s !== undefined ? (
                  <span className="clip-dur">{formatDuration(clip.duration_s)}</span>
                ) : null}
              </span>
              <span className="clip-body">
                <span className="clip-title" title={title}>
                  {title}
                </span>
                <span className="clip-meta">
                  {mapName}
                  {clip.player_name ? ` · POV ${clip.player_name}` : ''}
                </span>
                {tags.length > 0 ? (
                  <span className="tags clip-tags">
                    {tags.slice(0, 4).map((tag, index) => (
                      <span key={`${tag}-${index}`} className={`tag${tagClass(tag) ? ` ${tagClass(tag)}` : ''}`}>
                        {tag}
                      </span>
                    ))}
                    {tags.length > 4 ? <span className="tag">+{tags.length - 4}</span> : null}
                  </span>
                ) : null}
                <span className="clip-foot">
                  <span className="clip-chip">{presetName}</span>
                  <span className="clip-chip">{clip.resolution ?? '—'}</span>
                  <span className="clip-date">{formatMatchDate(clip.created_at)}</span>
                </span>
              </span>
            </button>
          );
        })}
      </div>
    );
  }

  return (
    <div className="page-scroll">
      <div className="top">
        <h1>Biblioteca</h1>
        <span className="count" title="Clipes renderizados">
          {formatInt(ordered.length)}
        </span>
        <span className="synced">clipes renderizados · prontos para assistir e baixar</span>
        <div className="grow" />
        <button type="button" className="btn sm" onClick={() => void handleRefresh()} disabled={refreshing}>
          <RotateIcon size={14} className={refreshing ? 'spin' : undefined} />
          Atualizar
        </button>
      </div>
      <div className="container">{content}</div>
      {openClip ? <ClipModal clip={openClip} onClose={() => setOpenId(null)} /> : null}
    </div>
  );
}
