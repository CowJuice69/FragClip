import { useEffect, useMemo, useRef, useState } from 'react';
import { CheckIcon } from '../../components/Icons';
import type { Moment, RoundInfo } from '../../types';
import { formatDuration, formatInt, plural, rankClass, sideLabel, tagClass } from '../../utils/format';

interface HighlightsTabProps {
  /** Momentos já ordenados por rank. */
  moments: Moment[];
  rounds: RoundInfo[];
  topN: number;
  auto: boolean;
  onToggleAuto: () => void;
  selected: Set<string>;
  onToggleMoment: (momentId: string) => void;
  onPickRound: (roundIndex: number) => void;
  pov: string;
  focusMomentId: string | null;
  onFocusHandled: () => void;
}

function roundResultWord(result: string | null | undefined): string {
  if (result === 'win') return 'vitória';
  if (result === 'loss') return 'derrota';
  return 'resultado indefinido';
}

export function HighlightsTab({
  moments,
  rounds,
  topN,
  auto,
  onToggleAuto,
  selected,
  onToggleMoment,
  onPickRound,
  pov,
  focusMomentId,
  onFocusHandled,
}: HighlightsTabProps) {
  const rowRefs = useRef<Record<string, HTMLButtonElement | null>>({});
  const [flashId, setFlashId] = useState<string | null>(null);

  const momentsByRound = useMemo(() => {
    const map = new Map<number, Moment[]>();
    for (const moment of moments) {
      if (moment.round === null || moment.round === undefined) continue;
      const list = map.get(moment.round);
      if (list) list.push(moment);
      else map.set(moment.round, [moment]);
    }
    return map;
  }, [moments]);

  const selectedRounds = useMemo(() => {
    const set = new Set<number>();
    for (const moment of moments) {
      if (selected.has(moment.id) && moment.round !== null && moment.round !== undefined) {
        set.add(moment.round);
      }
    }
    return set;
  }, [moments, selected]);

  // Rola até o momento focado (vindo do timeline ou da aba Round timeline) e dá um destaque breve.
  useEffect(() => {
    if (!focusMomentId) return;
    const el = rowRefs.current[focusMomentId];
    if (el) {
      el.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
      setFlashId(focusMomentId);
    }
    onFocusHandled();
  }, [focusMomentId, onFocusHandled]);

  useEffect(() => {
    if (!flashId) return;
    const timer = window.setTimeout(() => setFlashId(null), 1300);
    return () => window.clearTimeout(timer);
  }, [flashId]);

  return (
    <div className="tab-body">
      <div className="hlbar">
        <div className="t">
          Momentos detectados{' '}
          <small>
            {formatInt(moments.length)} {moments.length === 1 ? 'encontrado' : 'encontrados'} · POV {pov}
          </small>
        </div>
        <button
          type="button"
          className={`auto${auto ? ' on' : ''}`}
          role="switch"
          aria-checked={auto}
          onClick={onToggleAuto}
          title={
            auto
              ? 'Selecionando automaticamente os melhores momentos por rank. Desligue para escolher manualmente.'
              : 'Seleção manual ativa. Ligue para voltar ao top N automático.'
          }
        >
          Automático (top {formatInt(topN)})
          <span className={`switch${auto ? ' on' : ''}`} aria-hidden="true" />
        </button>
      </div>

      <div className="moments" role="group" aria-label="Momentos detectados">
        {moments.map((moment) => {
          const on = selected.has(moment.id);
          const subParts: string[] = [];
          if (moment.round !== null && moment.round !== undefined && moment.round > 0) {
            subParts.push(`Round ${moment.round}`);
          }
          const side = sideLabel(moment.side);
          if (side) subParts.push(side);
          const tags = Array.isArray(moment.tags) ? moment.tags : [];
          const title = (moment.title ?? '').trim() || 'Momento';
          return (
            <button
              key={moment.id}
              type="button"
              ref={(el) => {
                rowRefs.current[moment.id] = el;
              }}
              className={`m${on ? ' on' : ''}${flashId === moment.id ? ' flash' : ''}`}
              onClick={() => onToggleMoment(moment.id)}
              aria-pressed={on}
            >
              <span className="cb" aria-hidden="true">
                {on ? <CheckIcon size={11} /> : null}
              </span>
              <span className={`rank ${rankClass(moment.score)}`}>{formatInt(Math.round(moment.score ?? 0))}</span>
              <span className="mtitle">
                <span className="n" title={title}>
                  {title}
                </span>
                <span className="r">{subParts.join(' · ') || 'Momento'}</span>
              </span>
              <span className="tags">
                {tags.map((tag, index) => (
                  <span key={`${tag}-${index}`} className={`tag${tagClass(tag) ? ` ${tagClass(tag)}` : ''}`}>
                    {tag}
                  </span>
                ))}
              </span>
              {moment.duration_s !== null && moment.duration_s !== undefined ? (
                <span className="mdur">{formatDuration(moment.duration_s)}</span>
              ) : null}
            </button>
          );
        })}
      </div>

      {rounds.length > 0 ? (
        <div className="tl">
          <div className="tlh">
            <span>
              Timeline da partida · {formatInt(rounds.length)} {rounds.length === 1 ? 'round' : 'rounds'}
            </span>
            <div className="legend">
              <span>
                <i className="lgd lgd-w" />
                vitória
              </span>
              <span>
                <i className="lgd lgd-l" />
                derrota
              </span>
              <span>
                <i className="lgd lgd-k" />
                momento detectado
              </span>
            </div>
          </div>
          <div className="cells" role="group" aria-label="Rounds da partida">
            {rounds.map((round) => {
              const roundMoments = momentsByRound.get(round.index) ?? [];
              const hasMoment = Boolean(round.has_moment) || roundMoments.length > 0;
              const isSelected = selectedRounds.has(round.index);
              const tone = round.result === 'win' ? 'w' : round.result === 'loss' ? 'l' : 'n';
              const classes = [
                'cell',
                tone,
                hasMoment ? 'has-m' : '',
                isSelected ? 'sel' : '',
              ]
                .filter(Boolean)
                .join(' ');
              const tooltip = `Round ${round.index} · ${roundResultWord(round.result)}${
                hasMoment ? ` · ${plural(roundMoments.length, 'momento', 'momentos')}` : ''
              }`;
              return (
                <button
                  key={round.index}
                  type="button"
                  className={classes}
                  disabled={!hasMoment}
                  onClick={() => hasMoment && onPickRound(round.index)}
                  title={tooltip}
                  aria-label={tooltip}
                  aria-pressed={hasMoment ? isSelected : undefined}
                >
                  {round.index}
                  {hasMoment ? <i className="k" aria-hidden="true" /> : null}
                </button>
              );
            })}
          </div>
        </div>
      ) : null}
    </div>
  );
}
