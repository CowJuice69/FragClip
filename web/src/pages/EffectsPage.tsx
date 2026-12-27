import { useCallback, useEffect, useMemo, useState } from 'react';
import { api, toApiError } from '../api';
import { InlineError, Spinner } from '../components/Feedback';
import { CheckIcon, PlayIcon } from '../components/Icons';
import { useApp } from '../context/AppContext';
import { useToast } from '../context/ToastContext';
import type { Settings } from '../types';
import { formatInt, presetTone } from '../utils/format';

interface FormErrors {
  preset?: string;
  resolution?: string;
  topN?: string;
  leadIn?: string;
  leadOut?: string;
}

const FALLBACK_PRESETS = ['clean', 'flash', 'hype'];

function formatSecondsLabel(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—';
  return `${new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 2 }).format(value)} s`;
}

export function EffectsPage() {
  const { presets, resolutions, presetsLoaded, settings, refreshSettings, applySettings } = useApp();
  const toast = useToast();

  const [ready, setReady] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [initialized, setInitialized] = useState(false);

  const [preset, setPreset] = useState('clean');
  const [resolution, setResolution] = useState('1080p60');
  const [topN, setTopN] = useState('5');
  const [leadIn, setLeadIn] = useState('4');
  const [leadOut, setLeadOut] = useState('3');
  const [baseline, setBaseline] = useState<Settings | null>(null);
  const [errors, setErrors] = useState<FormErrors>({});
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    setRefreshing(true);
    await refreshSettings();
    setRefreshing(false);
    setReady(true);
  }, [refreshSettings]);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      await refreshSettings();
      if (!cancelled) setReady(true);
    })();
    return () => {
      cancelled = true;
    };
  }, [refreshSettings]);

  const applyToForm = useCallback(
    (next: Settings) => {
      setPreset(next.default_preset ?? 'clean');
      setResolution(next.default_resolution ?? '1080p60');
      setTopN(String(next.top_n ?? 5));
      setLeadIn(String(next.lead_in_s ?? 4));
      setLeadOut(String(next.lead_out_s ?? 3));
      setErrors({});
    },
    [],
  );

  // Inicializa o formulário uma única vez, quando os ajustes chegam da API.
  useEffect(() => {
    if (initialized || !settings) return;
    applyToForm(settings);
    setBaseline(settings);
    setInitialized(true);
  }, [applyToForm, initialized, settings]);

  const parsed = useMemo(
    () => ({
      topN: Number(topN),
      leadIn: Number(leadIn),
      leadOut: Number(leadOut),
    }),
    [topN, leadIn, leadOut],
  );

  const dirty = useMemo(() => {
    if (!baseline) return false;
    return (
      baseline.default_preset !== preset ||
      baseline.default_resolution !== resolution ||
      baseline.top_n !== parsed.topN ||
      baseline.lead_in_s !== parsed.leadIn ||
      baseline.lead_out_s !== parsed.leadOut
    );
  }, [baseline, preset, resolution, parsed]);

  if (!ready && !settings) {
    return (
      <div className="page-scroll">
        <div className="boot-inline">
          <Spinner size={22} label="Carregando efeitos" />
          <span>Carregando efeitos e ajustes…</span>
        </div>
      </div>
    );
  }

  if (ready && !settings) {
    return (
      <div className="page-scroll">
        <div className="top">
          <h1>Efeitos</h1>
        </div>
        <div className="container">
          <InlineError
            title="Não foi possível carregar os efeitos"
            message="Os presets e ajustes não puderam ser lidos do servidor local."
            onRetry={() => void load()}
          />
        </div>
      </div>
    );
  }

  const selectedResolution = resolutions.find((item) => item.id === resolution) ?? null;

  const handleSave = async () => {
    if (saving) return;
    const nextErrors: FormErrors = {};
    if (!topN.trim() || !Number.isInteger(parsed.topN) || parsed.topN < 1 || parsed.topN > 10) {
      nextErrors.topN = 'Use um número inteiro entre 1 e 10.';
    }
    if (!leadIn.trim() || !Number.isFinite(parsed.leadIn) || parsed.leadIn < 1 || parsed.leadIn > 8) {
      nextErrors.leadIn = 'Use um valor entre 1 e 8 segundos.';
    }
    if (!leadOut.trim() || !Number.isFinite(parsed.leadOut) || parsed.leadOut < 1 || parsed.leadOut > 6) {
      nextErrors.leadOut = 'Use um valor entre 1 e 6 segundos.';
    }
    if (presets.length > 0 && !presets.some((item) => item.id === preset)) {
      nextErrors.preset = 'Escolha um preset válido.';
    }
    if (resolutions.length > 0 && !resolutions.some((item) => item.id === resolution)) {
      nextErrors.resolution = 'Escolha uma resolução válida.';
    }
    setErrors(nextErrors);
    if (Object.keys(nextErrors).length > 0) return;

    setSaving(true);
    try {
      const updated = await api.putSettings({
        default_preset: preset,
        default_resolution: resolution,
        top_n: parsed.topN,
        lead_in_s: parsed.leadIn,
        lead_out_s: parsed.leadOut,
      });
      applySettings(updated);
      applyToForm(updated);
      setBaseline(updated);
      toast.success('Efeitos e ajustes salvos', 'Os padrões já valem para os próximos renders em Partidas.');
    } catch (error) {
      toast.error('Não foi possível salvar os ajustes', toApiError(error).detail);
    } finally {
      setSaving(false);
    }
  };

  const handleReset = () => {
    if (baseline) applyToForm(baseline);
  };

  const presetList =
    presets.length > 0
      ? presets
      : FALLBACK_PRESETS.map((id) => ({ id, name: id.charAt(0).toUpperCase() + id.slice(1), description: '' }));
  const selectedPreset = presetList.find((item) => item.id === preset) ?? null;

  return (
    <div className="page-scroll">
      <div className="top">
        <h1>Efeitos</h1>
        <span className="count">{formatInt(presetList.length)}</span>
        <span className="synced">presets de render e padrões de seleção de momentos</span>
        <div className="grow" />
        <button type="button" className="btn sm" onClick={() => void load()} disabled={refreshing}>
          {refreshing ? 'Atualizando…' : 'Recarregar'}
        </button>
      </div>

      <div className="container">
        <section className="card sec" aria-labelledby="sec-presets-title">
          <div className="sec-head">
            <div>
              <h2 id="sec-presets-title">Preset padrão</h2>
              <p>
                Os presets são aplicados na hora do render — a escolha aqui só define o padrão usado na página
                Partidas (dá para trocar em cada render, na barra de ações).
              </p>
            </div>
          </div>

          {presetsLoaded || presets.length > 0 ? (
            <div className="preset-grid" role="radiogroup" aria-label="Preset padrão">
              {presetList.map((item) => {
                const on = preset === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    role="radio"
                    aria-checked={on}
                    className={`preset${on ? ' on' : ''}`}
                    onClick={() => {
                      setPreset(item.id);
                      setErrors((prev) => ({ ...prev, preset: undefined }));
                    }}
                  >
                    <span className={`preset-visual tone-${presetTone(item.id)}`} aria-hidden="true">
                      <span className="pv-grad" />
                      <span className="pv-flash" />
                      <span className="pv-vig" />
                      <span className="pv-title">{item.name}</span>
                      <span className="pv-play">
                        <PlayIcon size={12} />
                      </span>
                    </span>
                    <span className="preset-top">
                      <span className={`radio${on ? ' on' : ''}`} aria-hidden="true" />
                      <span className="preset-name">{item.name}</span>
                      {on ? <span className="preset-cur">Padrão</span> : null}
                    </span>
                    <span className="preset-desc">{item.description || 'Preset de render do FragClip.'}</span>
                  </button>
                );
              })}
            </div>
          ) : (
            <p className="muted">Nenhum preset disponível no momento.</p>
          )}
          {errors.preset ? (
            <p className="error-text" role="alert">
              {errors.preset}
            </p>
          ) : null}
        </section>

        <section className="card sec" aria-labelledby="sec-output-title">
          <div className="sec-head">
            <div>
              <h2 id="sec-output-title">Saída e seleção</h2>
              <p>
                Resolução padrão dos clipes, quantidade de momentos no modo automático e margens de contexto antes e
                depois de cada momento.
              </p>
            </div>
          </div>

          <div className="form-grid">
            <label className="field">
              <span className="field-label">Resolução padrão</span>
              <select
                className="input"
                value={resolution}
                onChange={(event) => {
                  setResolution(event.target.value);
                  setErrors((prev) => ({ ...prev, resolution: undefined }));
                }}
              >
                {resolutions.length === 0 ? <option value={resolution}>{resolution}</option> : null}
                {resolutions.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.label}
                  </option>
                ))}
              </select>
              <span className="hint">
                {selectedResolution
                  ? `${selectedResolution.width}×${selectedResolution.height} · ${selectedResolution.fps} fps`
                  : 'Resolução e taxa de quadros usadas ao gerar os clipes.'}
              </span>
              {errors.resolution ? (
                <span className="error-text" role="alert">
                  {errors.resolution}
                </span>
              ) : null}
            </label>

            <label className="field">
              <span className="field-label">Top N de momentos</span>
              <input
                className="input"
                type="number"
                inputMode="numeric"
                min={1}
                max={10}
                step={1}
                value={topN}
                onChange={(event) => {
                  setTopN(event.target.value);
                  setErrors((prev) => ({ ...prev, topN: undefined }));
                }}
              />
              <span className="hint">Quantos momentos vêm marcados no modo automático (1–10).</span>
              {errors.topN ? (
                <span className="error-text" role="alert">
                  {errors.topN}
                </span>
              ) : null}
            </label>

            <label className="field">
              <span className="field-label">Contexto antes do momento (lead-in)</span>
              <input
                className="input"
                type="number"
                inputMode="decimal"
                min={1}
                max={8}
                step={0.5}
                value={leadIn}
                onChange={(event) => {
                  setLeadIn(event.target.value);
                  setErrors((prev) => ({ ...prev, leadIn: undefined }));
                }}
              />
              <span className="hint">Segundos gravados antes de cada momento (1–8 s).</span>
              {errors.leadIn ? (
                <span className="error-text" role="alert">
                  {errors.leadIn}
                </span>
              ) : null}
            </label>

            <label className="field">
              <span className="field-label">Contexto depois do momento (lead-out)</span>
              <input
                className="input"
                type="number"
                inputMode="decimal"
                min={1}
                max={6}
                step={0.5}
                value={leadOut}
                onChange={(event) => {
                  setLeadOut(event.target.value);
                  setErrors((prev) => ({ ...prev, leadOut: undefined }));
                }}
              />
              <span className="hint">Segundos gravados depois de cada momento (1–6 s).</span>
              {errors.leadOut ? (
                <span className="error-text" role="alert">
                  {errors.leadOut}
                </span>
              ) : null}
            </label>
          </div>

          <div className="sec-actions">
            <button type="button" className="btn primary" onClick={() => void handleSave()} disabled={!dirty || saving}>
              {saving ? <Spinner size={14} /> : <CheckIcon size={13} />}
              {saving ? 'Salvando…' : 'Salvar'}
            </button>
            {dirty ? (
              <button type="button" className="btn ghost" onClick={handleReset} disabled={saving}>
                Descartar alterações
              </button>
            ) : (
              <span className="saved-note">
                <CheckIcon size={12} />
                Tudo salvo
              </span>
            )}
            {selectedPreset && baseline ? (
              <span className="form-summary">
                Padrão atual: <b>{selectedPreset.name}</b> · <b>{resolution}</b> · top <b>{formatInt(baseline.top_n)}</b>{' '}
                · lead-in <b>{formatSecondsLabel(baseline.lead_in_s)}</b> · lead-out{' '}
                <b>{formatSecondsLabel(baseline.lead_out_s)}</b>
              </span>
            ) : null}
          </div>
        </section>

        <section className="card sec sec-note" aria-label="Como os efeitos funcionam">
          <p className="hint">
            <b>Como funciona:</b> o preset escolhido define o acabamento do clipe no momento do render — <b>Clean</b>{' '}
            aplica fade e título discreto, <b>Flash</b> adiciona um flash branco em cada kill e <b>Hype</b> combina
            flash, vinheta e título destacado. As mudanças de lead-in/lead-out e top N valem para as próximas análises
            e seleções automáticas.
          </p>
        </section>
      </div>
    </div>
  );
}
