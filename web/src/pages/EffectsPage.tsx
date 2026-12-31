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
  return `${new Intl.NumberFormat('en-US', { maximumFractionDigits: 2 }).format(value)} s`;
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

  // Initializes the form once, when the settings arrive from the API.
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
          <Spinner size={22} label="Loading effects" />
          <span>Loading effects and settings…</span>
        </div>
      </div>
    );
  }

  if (ready && !settings) {
    return (
      <div className="page-scroll">
        <div className="top">
          <h1>Effects</h1>
        </div>
        <div className="container">
          <InlineError
            title="Could not load effects"
            message="The presets and settings could not be read from the local server."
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
      nextErrors.topN = 'Use a whole number between 1 and 10.';
    }
    if (!leadIn.trim() || !Number.isFinite(parsed.leadIn) || parsed.leadIn < 1 || parsed.leadIn > 8) {
      nextErrors.leadIn = 'Use a value between 1 and 8 seconds.';
    }
    if (!leadOut.trim() || !Number.isFinite(parsed.leadOut) || parsed.leadOut < 1 || parsed.leadOut > 6) {
      nextErrors.leadOut = 'Use a value between 1 and 6 seconds.';
    }
    if (presets.length > 0 && !presets.some((item) => item.id === preset)) {
      nextErrors.preset = 'Choose a valid preset.';
    }
    if (resolutions.length > 0 && !resolutions.some((item) => item.id === resolution)) {
      nextErrors.resolution = 'Choose a valid resolution.';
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
      toast.success('Effects and settings saved', 'The defaults already apply to the next renders in Matches.');
    } catch (error) {
      toast.error('Could not save the settings', toApiError(error).detail);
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
        <h1>Effects</h1>
        <span className="count">{formatInt(presetList.length)}</span>
        <span className="synced">render presets and moment selection defaults</span>
        <div className="grow" />
        <button type="button" className="btn sm" onClick={() => void load()} disabled={refreshing}>
          {refreshing ? 'Refreshing…' : 'Reload'}
        </button>
      </div>

      <div className="container">
        <section className="card sec" aria-labelledby="sec-presets-title">
          <div className="sec-head">
            <div>
              <h2 id="sec-presets-title">Default preset</h2>
              <p>
                Presets are applied at render time — the choice here only sets the default used on the
                Matches page (you can change it for each render in the action bar).
              </p>
            </div>
          </div>

          {presetsLoaded || presets.length > 0 ? (
            <div className="preset-grid" role="radiogroup" aria-label="Default preset">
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
                      {on ? <span className="preset-cur">Default</span> : null}
                    </span>
                    <span className="preset-desc">{item.description || 'FragClip render preset.'}</span>
                  </button>
                );
              })}
            </div>
          ) : (
            <p className="muted">No presets available right now.</p>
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
              <h2 id="sec-output-title">Output and selection</h2>
              <p>
                Default clip resolution, number of moments in auto mode and context margins before and
                after each moment.
              </p>
            </div>
          </div>

          <div className="form-grid">
            <label className="field">
              <span className="field-label">Default resolution</span>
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
                  : 'Resolution and frame rate used when generating clips.'}
              </span>
              {errors.resolution ? (
                <span className="error-text" role="alert">
                  {errors.resolution}
                </span>
              ) : null}
            </label>

            <label className="field">
              <span className="field-label">Top N moments</span>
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
              <span className="hint">How many moments are checked in auto mode (1–10).</span>
              {errors.topN ? (
                <span className="error-text" role="alert">
                  {errors.topN}
                </span>
              ) : null}
            </label>

            <label className="field">
              <span className="field-label">Context before the moment (lead-in)</span>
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
              <span className="hint">Seconds recorded before each moment (1–8 s).</span>
              {errors.leadIn ? (
                <span className="error-text" role="alert">
                  {errors.leadIn}
                </span>
              ) : null}
            </label>

            <label className="field">
              <span className="field-label">Context after the moment (lead-out)</span>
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
              <span className="hint">Seconds recorded after each moment (1–6 s).</span>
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
              {saving ? 'Saving…' : 'Save'}
            </button>
            {dirty ? (
              <button type="button" className="btn ghost" onClick={handleReset} disabled={saving}>
                Discard changes
              </button>
            ) : (
              <span className="saved-note">
                <CheckIcon size={12} />
                All saved
              </span>
            )}
            {selectedPreset && baseline ? (
              <span className="form-summary">
                Current defaults: <b>{selectedPreset.name}</b> · <b>{resolution}</b> · top <b>{formatInt(baseline.top_n)}</b>{' '}
                · lead-in <b>{formatSecondsLabel(baseline.lead_in_s)}</b> · lead-out{' '}
                <b>{formatSecondsLabel(baseline.lead_out_s)}</b>
              </span>
            ) : null}
          </div>
        </section>

        <section className="card sec sec-note" aria-label="How effects work">
          <p className="hint">
            <b>How it works:</b> the chosen preset defines the clip finish at render time — <b>Clean</b>{' '}
            applies a fade and a discreet title, <b>Flash</b> adds a white flash on every kill and <b>Hype</b> combines
            flash, vignette and a bold title. Lead-in/lead-out and top N changes apply to the next analyses
            and automatic selections.
          </p>
        </section>
      </div>
    </div>
  );
}
