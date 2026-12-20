import React, { useEffect, useRef, useState } from 'react';
import {
  Activity,
  CheckCircle2,
  Pause,
  Play,
  PlusCircle,
  RotateCcw,
  Sliders,
  Thermometer,
} from 'lucide-react';
import { SimulationRunStatus } from '../hooks/useFrostwatchDashboard';
import {
  Reading,
  RiskAssessment,
  Shipment,
  SimulationPreset,
} from '../types/frostwatch';
import { formatISTDateTime } from '../utils/formatters';

interface SimulationCentrePanelProps {
  shipment: Shipment;
  readings: Reading[];
  riskAssessment: RiskAssessment | null;
  simStatus: SimulationRunStatus;
  simPreset: SimulationPreset;
  simStepIndex: number;
  simSubmitting: boolean;
  onStartLiveSimulation: (
    preset: Exclude<SimulationPreset, 'interactive'>,
    minTemp: number,
    maxTemp: number,
    options?: { ambientTemp?: number; delayMinutes?: number }
  ) => Promise<void>;
  onRunFullScenario?: (options: {
    preset: Exclude<SimulationPreset, 'interactive'>;
    minTemp: number;
    maxTemp: number;
    ambientTemp?: number;
    delayMinutes?: number;
    varyAmbient?: boolean;
  }) => Promise<unknown>;
  onPauseSimulation: () => void;
  onResumeSimulation: () => void;
  onResetSimulation: (minTemp?: number, maxTemp?: number) => Promise<void>;
  onSubmitManualReading: (payload: {
    temp_c: number;
    ambient_c: number;
    min_temp_c?: number;
    max_temp_c?: number;
  }) => Promise<unknown>;
  onSaveBoundaries: (minTemp: number, maxTemp: number) => Promise<boolean>;
  onOpenMonitoring: () => void;
}

const PRESETS: {
  id: Exclude<SimulationPreset, 'interactive'>;
  label: string;
  description: string;
  badgeClass: string;
}[] = [
  {
    id: 'fog_delay',
    label: 'Fog Delay (5.2°C → 2.0°C)',
    description: '9-step North India winter fog cooling trajectory reaching lower limit.',
    badgeClass: 'bg-[#EFF6FF] border-[#93C5FD] text-[#1D4ED8]',
  },
  {
    id: 'freeze_risk',
    label: 'Winter Freeze Exposure',
    description: 'Simulate a delayed vaccine shipment exposed to severe sub-zero winter temperatures.',
    badgeClass: 'bg-[#FFF1F2] border-[#FECDD3] text-[#9F1239]',
  },
  {
    id: 'normal',
    label: 'Normal Range (5.4°C → 4.5°C)',
    description: 'Stable readings comfortably inside configured 2–8°C storage band.',
    badgeClass: 'bg-[#ECFDF5] border-[#6EE7B7] text-[#0F766E]',
  },
  {
    id: 'warning',
    label: 'Boundary Warning (4.8°C → 2.3°C)',
    description: 'Payload cools into the 1.0°C warning margin above the lower threshold.',
    badgeClass: 'bg-[#FFFBEB] border-[#FCD34D] text-[#92400E]',
  },
  {
    id: 'lower_excursion',
    label: 'Lower Excursion (4.5°C → 1.3°C)',
    description: 'Simulates freeze-risk excursion dropping strictly below 2.0°C.',
    badgeClass: 'bg-[#FFF1F2] border-[#FECDD3] text-[#9F1239]',
  },
  {
    id: 'upper_excursion',
    label: 'Upper Excursion (5.6°C → 8.8°C)',
    description: 'Simulates warming excursion exceeding the 8.0°C upper threshold.',
    badgeClass: 'bg-[#FFF1F2] border-[#FECDD3] text-[#9F1239]',
  },
];

export const SimulationCentrePanel: React.FC<SimulationCentrePanelProps> = ({
  shipment,
  readings,
  riskAssessment,
  simStatus,
  simPreset,
  simStepIndex,
  simSubmitting,
  onStartLiveSimulation,
  onRunFullScenario,
  onPauseSimulation,
  onResumeSimulation,
  onResetSimulation,
  onSubmitManualReading,
  onSaveBoundaries,
  onOpenMonitoring,
}) => {
  const safeReadings = Array.isArray(readings) ? readings : [];

  const [selectedPreset, setSelectedPreset] =
    useState<Exclude<SimulationPreset, 'interactive'>>(
      simPreset === 'interactive' ? 'fog_delay' : simPreset
    );
  const [minTempInput, setMinTempInput] = useState<string>(
    typeof shipment?.min_temp === 'number' ? shipment.min_temp.toFixed(1) : '2.0'
  );
  const [maxTempInput, setMaxTempInput] = useState<string>(
    typeof shipment?.max_temp === 'number' ? shipment.max_temp.toFixed(1) : '8.0'
  );
  const [ambientInput, setAmbientInput] = useState<string>('-3.0');
  const [delayInput, setDelayInput] = useState<string>(
    String(shipment?.delay_minutes ?? 55)
  );
  const [manualTemp, setManualTemp] = useState<string>('3.4');
  const [manualAmbient, setManualAmbient] = useState<string>('-3.0');
  const [formError, setFormError] = useState<string | null>(null);
  const [formSuccess, setFormSuccess] = useState<string | null>(null);
  const [isManualPending, setIsManualPending] = useState<boolean>(false);
  const manualLockRef = useRef<boolean>(false);
  const lastManualSubmitAtRef = useRef<number>(0);

  useEffect(() => {
    setMinTempInput(
      typeof shipment?.min_temp === 'number' ? shipment.min_temp.toFixed(1) : '2.0'
    );
    setMaxTempInput(
      typeof shipment?.max_temp === 'number' ? shipment.max_temp.toFixed(1) : '8.0'
    );
    setDelayInput(String(shipment?.delay_minutes ?? 55));
  }, [shipment?.min_temp, shipment?.max_temp, shipment?.delay_minutes]);

  const parseBoundaries = (): { min: number; max: number } | null => {
    const min = Number.parseFloat(minTempInput);
    const max = Number.parseFloat(maxTempInput);
    if (!Number.isFinite(min) || min < -30 || min > 45) {
      setFormError('Minimum threshold must be between -30.0°C and 45.0°C.');
      return null;
    }
    if (!Number.isFinite(max) || max < -30 || max > 45) {
      setFormError('Maximum threshold must be between -30.0°C and 45.0°C.');
      return null;
    }
    if (min >= max) {
      setFormError('Minimum temperature threshold must be strictly less than maximum threshold.');
      return null;
    }
    setFormError(null);
    return { min, max };
  };

  const parseScenarioConfig = (): {
    min: number;
    max: number;
    ambient: number;
    delay: number;
  } | null => {
    const bounds = parseBoundaries();
    if (!bounds) return null;
    const ambient = Number.parseFloat(ambientInput);
    const delay = Number.parseInt(delayInput, 10);
    if (!Number.isFinite(ambient) || ambient < -40 || ambient > 55) {
      setFormError('Starting ambient temperature must be between -40.0°C and 55.0°C.');
      return null;
    }
    if (!Number.isFinite(delay) || delay < 0 || delay > 1440) {
      setFormError('Fog delay duration must be between 0 and 1440 minutes.');
      return null;
    }
    setFormError(null);
    return { ...bounds, ambient, delay };
  };

  const handleStart = async () => {
    const cfg = parseScenarioConfig();
    if (!cfg) return;
    await onStartLiveSimulation(selectedPreset, cfg.min, cfg.max, {
      ambientTemp: cfg.ambient,
      delayMinutes: cfg.delay,
    });
  };

  const handleRunFullScenario = async () => {
    if (!onRunFullScenario) return;
    const cfg = parseScenarioConfig();
    if (!cfg) return;
    setFormSuccess(null);
    await onRunFullScenario({
      preset: selectedPreset,
      minTemp: cfg.min,
      maxTemp: cfg.max,
      ambientTemp: cfg.ambient,
      delayMinutes: cfg.delay,
      varyAmbient: true,
    });
  };

  const handleSaveBoundaries = async (e: React.FormEvent) => {
    e.preventDefault();
    if (simSubmitting || manualLockRef.current) return;
    const bounds = parseBoundaries();
    if (!bounds) return;
    setFormSuccess(null);
    const ok = await onSaveBoundaries(bounds.min, bounds.max);
    if (ok) {
      setFormSuccess(
        `Configured boundaries updated to ${bounds.min.toFixed(1)}°C – ${bounds.max.toFixed(1)}°C.`
      );
    } else {
      setFormError('Failed to update configured boundaries. Please retry.');
    }
  };

  const handleManualSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (simSubmitting || manualLockRef.current) return;
    const nowMs = Date.now();
    if (nowMs - lastManualSubmitAtRef.current < 1000) {
      setFormError('Rapid duplicate click prevented. Wait 1 second before submitting another reading.');
      return;
    }

    const bounds = parseBoundaries();
    if (!bounds) return;
    const temp = Number.parseFloat(manualTemp);
    const ambient = Number.parseFloat(manualAmbient);
    if (!Number.isFinite(temp) || temp < -30 || temp > 45) {
      setFormError(
        'Manual payload temperature must be between -30.0°C and 45.0°C. Ensure values are entered in Celsius (°C), not Fahrenheit.'
      );
      setFormSuccess(null);
      return;
    }
    if (!Number.isFinite(ambient) || ambient < -40 || ambient > 55) {
      setFormError(
        'Manual ambient temperature must be between -40.0°C and 55.0°C (Celsius).'
      );
      setFormSuccess(null);
      return;
    }

    manualLockRef.current = true;
    lastManualSubmitAtRef.current = nowMs;
    setIsManualPending(true);
    setFormError(null);
    setFormSuccess(null);
    try {
      const roundedTemp = Math.round(temp * 10) / 10;
      const roundedAmbient = Math.round(ambient * 10) / 10;
      const result = await onSubmitManualReading({
        temp_c: roundedTemp,
        ambient_c: roundedAmbient,
        min_temp_c: bounds.min,
        max_temp_c: bounds.max,
      });
      if (result) {
        setFormSuccess(
          `Saved simulated reading (${roundedTemp.toFixed(1)}°C payload, ${roundedAmbient.toFixed(1)}°C ambient) to the active replay.`
        );
      } else {
        setFormError('Unable to persist simulated reading. Check backend connectivity or validation limits.');
      }
    } finally {
      manualLockRef.current = false;
      setIsManualPending(false);
    }
  };

  const statusBadgeClass =
    simStatus === 'running'
      ? 'bg-[#ECFDF5] border-[#0D9488] text-[#0F766E]'
      : simStatus === 'paused'
        ? 'bg-[#FFFBEB] border-[#D97706] text-[#92400E]'
        : simStatus === 'completed'
          ? 'bg-[#EFF6FF] border-[#2563EB] text-[#1D4ED8]'
          : 'bg-[#F4F8FF] border-[#D5E3F5] text-[#4C627D]';

  const firstSimReading = safeReadings.length > 0 ? safeReadings[0] : null;
  const latestSimReading =
    safeReadings.length > 0 ? safeReadings[safeReadings.length - 1] : null;

  return (
    <div className="space-y-6">
      {/* Header + Explicit SIMULATED Notice */}
      <div className="bg-white rounded-2xl border border-[#D5E3F5] p-5 sm:p-6 space-y-4">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4 pb-4 border-b border-[#EDF4FF]">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="font-display text-lg sm:text-xl font-bold text-[#16263D]">
                Simulation Centre
              </h3>
              <span className="font-mono text-[11px] font-bold px-2.5 py-0.5 rounded bg-[#CCFBF1] border border-[#0D9488] text-[#0F766E]">
                SOURCE: SIMULATED
              </span>
              <span
                className={`font-mono text-[11px] font-bold px-2.5 py-0.5 rounded border uppercase ${statusBadgeClass}`}
              >
                Status: {simStatus}
                {simStatus === 'running' || simStatus === 'paused'
                  ? ` (${simStepIndex}/9)`
                  : ''}
              </span>
            </div>
            <p className="text-xs sm:text-sm text-[#5A718E] mt-1">
              Generate a fresh replay ID with advancing UTC timestamps, varying
              ambient conditions, configurable fog delay duration, and illustrative
              storage limits. Simulated readings are never labelled as physical sensor
              measurements.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {onRunFullScenario && (
              <button
                type="button"
                onClick={() => void handleRunFullScenario()}
                disabled={simStatus === 'running' || simSubmitting}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-[#0D9488] hover:bg-[#0F766E] disabled:opacity-50 text-xs font-bold text-white border-2 border-[#16263D] shadow-[2px_2px_0px_#16263D] cursor-pointer"
              >
                <Activity className="w-3.5 h-3.5" />
                <span>Run Full 9-Step Replay</span>
              </button>
            )}

            <button
              type="button"
              onClick={() => void handleStart()}
              disabled={simStatus === 'running' || simSubmitting}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-[#2563EB] hover:bg-[#1D4ED8] disabled:opacity-50 text-xs font-bold text-white border-2 border-[#16263D] shadow-[2px_2px_0px_#16263D] cursor-pointer"
            >
              <Play className="w-3.5 h-3.5" />
              <span>Start Simulation</span>
            </button>

            <button
              type="button"
              onClick={onPauseSimulation}
              disabled={simStatus !== 'running'}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-[#FFFBEB] hover:bg-[#FEF3C7] disabled:opacity-50 text-xs font-bold text-[#92400E] border-2 border-[#16263D] cursor-pointer"
            >
              <Pause className="w-3.5 h-3.5" />
              <span>Pause</span>
            </button>

            <button
              type="button"
              onClick={onResumeSimulation}
              disabled={simStatus !== 'paused'}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-[#ECFDF5] hover:bg-[#D1FAE5] disabled:opacity-50 text-xs font-bold text-[#0F766E] border-2 border-[#16263D] cursor-pointer"
            >
              <Play className="w-3.5 h-3.5" />
              <span>Resume</span>
            </button>

            <button
              type="button"
              onClick={() =>
                void onResetSimulation(
                  Number.parseFloat(minTempInput) || 2.0,
                  Number.parseFloat(maxTempInput) || 8.0
                )
              }
              disabled={simSubmitting}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-white hover:bg-[#F4F8FF] disabled:opacity-50 text-xs font-bold text-[#16263D] border-2 border-[#16263D] cursor-pointer"
            >
              <RotateCcw className="w-3.5 h-3.5" />
              <span>Reset</span>
            </button>
          </div>
        </div>

        {formError && (
          <div
            role="alert"
            className="rounded-xl bg-[#FFF1F2] border border-[#FECDD3] px-4 py-2.5 text-xs font-semibold text-[#9F1239]"
          >
            {formError}
          </div>
        )}

        {formSuccess && (
          <div
            role="status"
            className="rounded-xl bg-[#ECFDF5] border border-[#A7F3D0] px-4 py-2.5 text-xs font-semibold text-[#0F766E] flex items-center gap-2"
          >
            <CheckCircle2 className="w-4 h-4 shrink-0 text-[#0D9488]" />
            <span>{formSuccess}</span>
          </div>
        )}

        {/* Scenario Presets */}
        <div>
          <div className="text-xs font-bold uppercase tracking-wider text-[#5A718E] mb-2.5">
            Select Simulation Scenario Preset
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
            {PRESETS.map((preset) => {
              const active = selectedPreset === preset.id;
              return (
                <button
                  key={preset.id}
                  type="button"
                  onClick={() => {
                    setSelectedPreset(preset.id);
                    if (preset.id === 'freeze_risk') {
                      setAmbientInput('-6.0');
                    } else if (preset.id === 'upper_excursion') {
                      setAmbientInput('1.5');
                    } else {
                      setAmbientInput('-3.0');
                    }
                  }}
                  aria-pressed={active}
                  className={`rounded-xl border-2 p-3.5 text-left transition-all cursor-pointer ${
                    active
                      ? 'border-[#16263D] bg-[#EAF2FF] shadow-[3px_3px_0px_#2563EB]'
                      : 'border-[#D5E3F5] bg-[#F8FAFD] hover:border-[#7CA6E8]'
                  }`}
                >
                  <span
                    className={`inline-block font-mono text-[10px] font-bold px-2 py-0.5 rounded border ${preset.badgeClass}`}
                  >
                    {preset.id.replace(/_/g, ' ').toUpperCase()}
                  </span>
                  <div className="font-display text-xs font-bold text-[#16263D] mt-2">
                    {preset.label}
                  </div>
                  <p className="text-[11px] text-[#5A718E] mt-1 leading-snug">
                    {preset.description}
                  </p>
                </button>
              );
            })}
          </div>
        </div>
      </div>

      {/* Configurable Boundaries + Manual Timestamped Reading Injection */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <form
          onSubmit={(e) => void handleSaveBoundaries(e)}
          className="lg:col-span-5 bg-white rounded-2xl border border-[#D5E3F5] p-5 sm:p-6 space-y-4"
        >
          <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-[#2563EB]">
            <Sliders className="w-4 h-4" />
            <span>Configurable Temperature Boundaries</span>
          </div>
          <p className="text-xs text-[#5A718E] leading-relaxed">
            Adjust illustrative storage limits for {shipment.shipment_id}. Actual
            vaccine stability ranges and freeze sensitivity are product-specific.
          </p>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label
                htmlFor="sim-min-temp"
                className="block text-xs font-semibold text-[#16263D] mb-1"
              >
                Minimum (°C)
              </label>
              <input
                id="sim-min-temp"
                type="number"
                step="0.1"
                value={minTempInput}
                onChange={(e) => setMinTempInput(e.target.value)}
                className="w-full rounded-xl border border-[#D5E3F5] bg-[#F4F8FF] px-3 py-2 font-mono text-sm font-bold text-[#16263D] focus:outline-none focus:ring-2 focus:ring-[#2563EB]"
              />
            </div>
            <div>
              <label
                htmlFor="sim-max-temp"
                className="block text-xs font-semibold text-[#16263D] mb-1"
              >
                Maximum (°C)
              </label>
              <input
                id="sim-max-temp"
                type="number"
                step="0.1"
                value={maxTempInput}
                onChange={(e) => setMaxTempInput(e.target.value)}
                className="w-full rounded-xl border border-[#D5E3F5] bg-[#F4F8FF] px-3 py-2 font-mono text-sm font-bold text-[#16263D] focus:outline-none focus:ring-2 focus:ring-[#2563EB]"
              />
            </div>
            <div>
              <label
                htmlFor="sim-ambient-temp"
                className="block text-xs font-semibold text-[#16263D] mb-1"
              >
                Ambient Start (°C)
              </label>
              <input
                id="sim-ambient-temp"
                type="number"
                step="0.5"
                min="-40"
                max="55"
                value={ambientInput}
                onChange={(e) => setAmbientInput(e.target.value)}
                className="w-full rounded-xl border border-[#D5E3F5] bg-[#F4F8FF] px-3 py-2 font-mono text-sm font-bold text-[#16263D] focus:outline-none focus:ring-2 focus:ring-[#2563EB]"
              />
            </div>
            <div>
              <label
                htmlFor="sim-delay-minutes"
                className="block text-xs font-semibold text-[#16263D] mb-1"
              >
                Fog Delay (min)
              </label>
              <input
                id="sim-delay-minutes"
                type="number"
                step="5"
                min="0"
                max="1440"
                value={delayInput}
                onChange={(e) => setDelayInput(e.target.value)}
                className="w-full rounded-xl border border-[#D5E3F5] bg-[#F4F8FF] px-3 py-2 font-mono text-sm font-bold text-[#16263D] focus:outline-none focus:ring-2 focus:ring-[#2563EB]"
              />
            </div>
          </div>

          <button
            type="submit"
            disabled={simSubmitting}
            className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl bg-[#EAF2FF] hover:bg-[#DBEAFE] border-2 border-[#16263D] text-xs font-bold uppercase tracking-wide text-[#16263D] cursor-pointer disabled:opacity-60"
          >
            <span>Save Boundaries to Backend</span>
          </button>
        </form>

        <form
          onSubmit={(e) => void handleManualSubmit(e)}
          className="lg:col-span-7 bg-white rounded-2xl border border-[#D5E3F5] p-5 sm:p-6 space-y-4"
        >
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-[#0F766E]">
              <Thermometer className="w-4 h-4" />
              <span>Manual Simulated Reading Ingestion</span>
            </div>
            <span className="font-mono text-[10px] font-bold px-2 py-0.5 rounded bg-[#CCFBF1] text-[#0F766E]">
              POST /readings/simulated
            </span>
          </div>
          <p className="text-xs text-[#5A718E]">
            Inject a custom timestamped reading into the active replay in the
            backend store and immediately re-run the Python deterministic risk engine.
          </p>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label
                htmlFor="sim-manual-temp"
                className="block text-xs font-semibold text-[#16263D] mb-1"
              >
                Payload Temperature (°C)
              </label>
              <input
                id="sim-manual-temp"
                type="number"
                step="0.1"
                min="-30"
                max="45"
                value={manualTemp}
                onChange={(e) => setManualTemp(e.target.value)}
                className="w-full rounded-xl border border-[#D5E3F5] bg-white px-3 py-2 font-mono text-sm font-bold text-[#16263D] focus:outline-none focus:ring-2 focus:ring-[#0D9488]"
              />
              <span className="mt-1 block text-[11px] text-[#5A718E]">
                Celsius (°C) only · Range: -30.0°C to 45.0°C
              </span>
            </div>
            <div>
              <label
                htmlFor="sim-manual-ambient"
                className="block text-xs font-semibold text-[#16263D] mb-1"
              >
                Ambient Temperature (°C)
              </label>
              <input
                id="sim-manual-ambient"
                type="number"
                step="0.1"
                min="-40"
                max="55"
                value={manualAmbient}
                onChange={(e) => setManualAmbient(e.target.value)}
                className="w-full rounded-xl border border-[#D5E3F5] bg-white px-3 py-2 font-mono text-sm font-bold text-[#16263D] focus:outline-none focus:ring-2 focus:ring-[#0D9488]"
              />
              <span className="mt-1 block text-[11px] text-[#5A718E]">
                Celsius (°C) only · Range: -40.0°C to 55.0°C
              </span>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
            <div className="text-xs text-[#5A718E]">
              Quick test values:{' '}
              {[
                { label: '5.0°C Normal', val: '5.0' },
                { label: '2.5°C Warning', val: '2.5' },
                { label: '2.0°C Boundary', val: '2.0' },
                { label: '1.2°C Excursion', val: '1.2' },
              ].map((q) => (
                <button
                  key={q.val}
                  type="button"
                  onClick={() => setManualTemp(q.val)}
                  className="mr-1.5 mb-1 px-2 py-0.5 rounded bg-[#F4F8FF] border border-[#D5E3F5] font-mono text-[11px] font-semibold text-[#2563EB] hover:bg-[#DBEAFE] cursor-pointer"
                >
                  {q.label}
                </button>
              ))}
            </div>

            <button
              type="submit"
              disabled={simSubmitting || isManualPending}
              aria-busy={simSubmitting || isManualPending}
              className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-[#0D9488] hover:bg-[#0F766E] disabled:opacity-60 text-xs font-bold uppercase tracking-wide text-white border-2 border-[#16263D] shadow-[2px_2px_0px_#16263D] cursor-pointer"
            >
              <PlusCircle className="w-4 h-4" />
              <span>{simSubmitting || isManualPending ? 'Persisting...' : 'Inject Simulated Reading'}</span>
            </button>
          </div>
        </form>
      </div>

      {/* Live Simulated Output Snapshot */}
      <div className="bg-white rounded-2xl border border-[#D5E3F5] p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="flex items-start gap-3">
          <span className="w-10 h-10 rounded-xl bg-[#EFF6FF] border border-[#BFDBFE] flex items-center justify-center text-[#2563EB] shrink-0">
            <Activity className="w-5 h-5" />
          </span>
          <div className="text-xs space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-bold text-[#16263D] text-sm">
                Active Replay Snapshot ({safeReadings.length} simulated readings)
              </span>
              <span className="font-mono text-[11px] font-bold px-2 py-0.5 rounded bg-[#EFF6FF] border border-[#BFDBFE] text-[#1D4ED8]">
                {shipment.active_replay_id ?? 'No active replay'}
              </span>
              <span
                className={`font-mono text-[11px] font-bold px-2 py-0.5 rounded border ${
                  riskAssessment?.is_stale
                    ? 'bg-[#FFFBEB] border-[#FCD34D] text-[#92400E]'
                    : 'bg-[#ECFDF5] border-[#A7F3D0] text-[#0F766E]'
                }`}
              >
                {riskAssessment?.is_stale
                  ? `STALE (${riskAssessment.reading_age_minutes?.toFixed(1) ?? '—'}m)`
                  : `FRESH (${riskAssessment?.reading_age_minutes?.toFixed(1) ?? '0.0'}m)`}
              </span>
            </div>
            <div className="text-[#4C627D]">
              Latest:{' '}
              <strong className="font-mono text-[#16263D]">
                {latestSimReading ? `${latestSimReading.temp_c.toFixed(1)}°C` : 'None'}
              </strong>{' '}
              · Delay:{' '}
              <strong className="font-mono text-[#16263D]">
                {shipment.delay_minutes} min
              </strong>{' '}
              · Classification:{' '}
              <strong className="text-[#16263D]">
                {riskAssessment?.risk_state ?? 'Insufficient monitoring data'}
              </strong>
            </div>
            <div className="text-[#5A718E] font-mono text-[11px]">
              Window Start: {formatISTDateTime(firstSimReading?.timestamp)} · End:{' '}
              {formatISTDateTime(latestSimReading?.timestamp)}
            </div>
          </div>
        </div>

        <button
          type="button"
          onClick={onOpenMonitoring}
          className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-[#EFF6FF] hover:bg-[#DBEAFE] border border-[#93C5FD] text-xs font-bold text-[#1D4ED8] whitespace-nowrap cursor-pointer"
        >
          <span>View Chart &amp; Reading Table</span>
        </button>
      </div>
    </div>
  );
};
