import axios from 'axios';
import { useCallback, useEffect, useRef, useState } from 'react';
import { extractApiErrorMessage, frostwatchApi } from '../services/apiClient';
import {
  AgentAnalysisResult,
  Decision,
  HardwareStatus,
  Reading,
  ResponseOption,
  ResponseOptionCode,
  RiskAssessment,
  Shipment,
  SimulationPreset,
} from '../types/frostwatch';

const DEFAULT_SHIPMENT_ID = 'FW-001';

const STREAM_SEQUENCES: Record<Exclude<SimulationPreset, 'interactive'>, number[]> = {
  fog_delay: [5.2, 4.8, 4.4, 4.0, 3.6, 3.2, 2.8, 2.4, 2.0],
  freeze_risk: [5.0, 4.2, 3.5, 3.0, 2.4, 1.5, 0.5, -0.2, -0.6],
  normal: [5.4, 5.1, 4.9, 4.8, 4.7, 4.6, 4.6, 4.5, 4.5],
  warning: [4.8, 4.3, 3.9, 3.5, 3.1, 2.8, 2.6, 2.4, 2.3],
  lower_excursion: [4.5, 3.9, 3.3, 2.8, 2.3, 2.0, 1.7, 1.5, 1.3],
  upper_excursion: [5.6, 6.1, 6.6, 7.1, 7.5, 7.9, 8.2, 8.5, 8.8],
};

export type SimulationRunStatus = 'idle' | 'running' | 'paused' | 'completed';

function asStringArray(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((item): item is string => typeof item === 'string')
    : [];
}

function normalizeRiskAssessment(raw: unknown): RiskAssessment | null {
  if (!raw || typeof raw !== 'object') return null;
  const r = raw as Partial<RiskAssessment>;
  const trendRaw = r.temperature_trend;
  return {
    ...(r as RiskAssessment),
    excursions_detected: Array.isArray(r.excursions_detected)
      ? r.excursions_detected
      : [],
    available_evidence: asStringArray(r.available_evidence),
    missing_information: asStringArray(r.missing_information),
    limitations: asStringArray(r.limitations),
    temperature_trend:
      trendRaw && typeof trendRaw === 'object'
        ? trendRaw
        : {
            direction: 'insufficient_data',
            rate_c_per_minute: null,
            rate_c_per_hour: null,
            delta_c: null,
            observation_window_minutes: null,
            sample_count: 0,
          },
  };
}

function normalizeAgentAnalysis(raw: unknown): AgentAnalysisResult | null {
  if (!raw || typeof raw !== 'object') return null;
  const a = raw as Partial<AgentAnalysisResult>;
  return {
    ...(a as AgentAnalysisResult),
    findings: asStringArray(a.findings),
    evidence_retrieved: asStringArray(a.evidence_retrieved),
    operational_considerations: asStringArray(a.operational_considerations),
    recommended_options: asStringArray(a.recommended_options),
    missing_information: asStringArray(a.missing_information),
    uncertainty_and_limitations: asStringArray(a.uncertainty_and_limitations),
    required_setup_steps: asStringArray(a.required_setup_steps),
    recorded_facts: asStringArray(a.recorded_facts),
    risk_findings: asStringArray(a.risk_findings),
    possible_next_steps: asStringArray(a.possible_next_steps),
    tools_called: asStringArray(a.tools_called),
  };
}

export function useFrostwatchDashboard(shipmentId: string = DEFAULT_SHIPMENT_ID) {
  const [shipment, setShipment] = useState<Shipment | null>(null);
  const [latestReading, setLatestReading] = useState<Reading | null>(null);
  const [readings, setReadings] = useState<Reading[]>([]);
  const [hardwareStatus, setHardwareStatus] = useState<HardwareStatus | null>(null);
  const [hardwareReadings, setHardwareReadings] = useState<Reading[]>([]);
  const [riskAssessment, setRiskAssessment] = useState<RiskAssessment | null>(null);
  const [responseOptions, setResponseOptions] = useState<ResponseOption[]>([]);
  const [agentAnalysis, setAgentAnalysis] = useState<AgentAnalysisResult | null>(null);
  const [decisions, setDecisions] = useState<Decision[]>([]);

  const [selectedOption, setSelectedOptionState] = useState<ResponseOptionCode | null>(
    'SEND_BACKUP_EQUIPMENT'
  );
  const [loading, setLoading] = useState<boolean>(true);
  const [replaying, setReplaying] = useState<boolean>(false);
  const [analyzing, setAnalyzing] = useState<boolean>(false);
  const [submittingDecision, setSubmittingDecision] = useState<boolean>(false);
  const [simSubmitting, setSimSubmitting] = useState<boolean>(false);

  // Interactive Simulation Centre state
  const [simStatus, setSimStatus] = useState<SimulationRunStatus>('idle');
  const [simPreset, setSimPreset] = useState<SimulationPreset>('fog_delay');
  const [simStepIndex, setSimStepIndex] = useState<number>(0);
  const simTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const simAmbientOverrideRef = useRef<number | null>(null);
  const agentAnalysisReplayRef = useRef<string | null>(null);
  const replayInFlightRef = useRef<boolean>(false);
  const streamInFlightRef = useRef<boolean>(false);
  const manualSubmitInFlightRef = useRef<boolean>(false);
  const boundarySaveInFlightRef = useRef<boolean>(false);
  const analysisInFlightRef = useRef<boolean>(false);
  const approvalInFlightRef = useRef<boolean>(false);

  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [approvalError, setApprovalError] = useState<string | null>(null);
  const [replayBanner, setReplayBanner] = useState<string | null>(null);
  const [latestSavedDecision, setLatestSavedDecision] = useState<Decision | null>(null);

  const setSelectedOption = useCallback((option: ResponseOptionCode | null) => {
    setSelectedOptionState(option);
    setApprovalError(null);
  }, []);

  const clearSimTimer = useCallback(() => {
    if (simTimerRef.current !== null) {
      clearTimeout(simTimerRef.current);
      simTimerRef.current = null;
    }
  }, []);

  const loadShipmentBundle = useCallback(
    async (initializeIfMissing: boolean) => {
      try {
        setErrorMessage(null);
        let detail;
        try {
          detail = await frostwatchApi.getShipment(shipmentId);
        } catch (err) {
          if (
            initializeIfMissing &&
            axios.isAxiosError(err) &&
            err.response?.status === 404
          ) {
            await frostwatchApi.startScenario();
            detail = await frostwatchApi.getShipment(shipmentId);
          } else {
            throw err;
          }
        }

        const [
          activeReadingsRes,
          activeRiskRes,
          decisionsRes,
          hwReadingsRes,
        ] = await Promise.all([
          frostwatchApi.getReadings(shipmentId, 'asc', 'SIMULATED'),
          frostwatchApi.getRisk(shipmentId, 'SIMULATED'),
          frostwatchApi.getDecisions(shipmentId),
          frostwatchApi
            .getReadings(shipmentId, 'desc', 'HARDWARE')
            .catch(() => ({ readings: [] as Reading[] })),
        ]);

        if (!detail || typeof detail !== 'object' || !detail.shipment || typeof detail.shipment !== 'object') {
          throw new Error('Backend API did not return valid shipment details.');
        }

        const nextReadings = Array.isArray(activeReadingsRes?.readings)
          ? activeReadingsRes.readings
          : [];
        const nextHwReadings = Array.isArray(hwReadingsRes?.readings)
          ? hwReadingsRes.readings.filter((r) => r?.reading_source === 'HARDWARE')
          : [];
        const nextResponseOptions = Array.isArray(detail.response_options)
          ? detail.response_options
          : [];
        const nextDecisions = Array.isArray(decisionsRes?.decisions)
          ? decisionsRes.decisions
          : [];
        const nextRisk = normalizeRiskAssessment(activeRiskRes?.assessment);

        setShipment(detail.shipment);
        setHardwareStatus(detail.hardware_status ?? null);
        setHardwareReadings(nextHwReadings);
        setResponseOptions(nextResponseOptions);

        setReadings(nextReadings);
        setLatestReading(
          nextReadings.length > 0 ? nextReadings[nextReadings.length - 1] : null
        );
        setRiskAssessment(nextRisk);

        setDecisions(nextDecisions);

        if (
          agentAnalysisReplayRef.current !== null &&
          agentAnalysisReplayRef.current !== detail.shipment.active_replay_id
        ) {
          agentAnalysisReplayRef.current = null;
          setAgentAnalysis(null);
        }

        const activeReplayDecision =
          nextDecisions.find(
            (d) => d.replay_id === detail.shipment.active_replay_id
          ) ?? null;
        setLatestSavedDecision(activeReplayDecision);
        return detail.shipment;
      } catch (err) {
        setErrorMessage(extractApiErrorMessage(err));
        return null;
      } finally {
        setLoading(false);
      }
    },
    [shipmentId]
  );

  useEffect(() => {
    void loadShipmentBundle(true);
  }, [loadShipmentBundle]);

  useEffect(() => {
    return () => clearSimTimer();
  }, [clearSimTimer]);

  const replayFogScenario = useCallback(
    async (options?: {
      preset?: SimulationPreset;
      minTemp?: number;
      maxTemp?: number;
      ambientTemp?: number;
      delayMinutes?: number;
      varyAmbient?: boolean;
    }) => {
      if (replayInFlightRef.current) return null;
      replayInFlightRef.current = true;
      try {
        clearSimTimer();
        setSimStatus('idle');
        setSimStepIndex(0);
        setReplaying(true);
        setErrorMessage(null);
        setApprovalError(null);
        setReplayBanner(null);
        setLatestSavedDecision(null);
        agentAnalysisReplayRef.current = null;
        setAgentAnalysis(null);
        const started = await frostwatchApi.startScenario({
          preset: options?.preset ?? 'fog_delay',
          min_temp_c: options?.minTemp,
          max_temp_c: options?.maxTemp,
          ambient_temp_c: options?.ambientTemp,
          delay_minutes: options?.delayMinutes,
          vary_ambient: options?.varyAmbient ?? true,
        });
        await loadShipmentBundle(false);
        setReplayBanner(
          `Simulated replay ${started.replay_id} initialized (${started.readings_generated} readings, source: ${started.reading_source}). Prior audit history preserved.`
        );
        return started;
      } catch (err) {
        setErrorMessage(extractApiErrorMessage(err));
        return null;
      } finally {
        replayInFlightRef.current = false;
        setReplaying(false);
      }
    },
    [clearSimTimer, loadShipmentBundle]
  );

  // Interactive Simulation Centre: Start / Pause / Resume / Reset
  const sendNextStreamPoint = useCallback(
    async (
      preset: Exclude<SimulationPreset, 'interactive'>,
      index: number,
      minTemp: number,
      maxTemp: number
    ) => {
      const seq = STREAM_SEQUENCES[preset];
      if (index >= seq.length) {
        clearSimTimer();
        setSimStatus('completed');
        return;
      }
      if (streamInFlightRef.current) return;
      streamInFlightRef.current = true;
      try {
        setSimSubmitting(true);
        const customAmbient = simAmbientOverrideRef.current;
        const ambient =
          customAmbient !== null
            ? Number((customAmbient - index * 0.25).toFixed(1))
            : preset === 'upper_excursion'
              ? Number((1.5 + index * 0.15).toFixed(1))
              : preset === 'freeze_risk'
                ? Number((-4.5 - index * 0.25).toFixed(1))
                : Number((-0.8 - index * 0.28).toFixed(1));
        await frostwatchApi.ingestSimulatedReading(shipmentId, {
          temp_c: seq[index],
          ambient_c: ambient,
          min_temp_c: minTemp,
          max_temp_c: maxTemp,
          sensor_id: `SIM-${preset.toUpperCase()}`,
        });
        agentAnalysisReplayRef.current = null;
        setAgentAnalysis(null);
        setSimStepIndex(index + 1);
        await loadShipmentBundle(false);
        if (index + 1 >= seq.length) {
          clearSimTimer();
          setSimStatus('completed');
        }
      } catch (err) {
        clearSimTimer();
        setSimStatus('paused');
        setErrorMessage(extractApiErrorMessage(err));
      } finally {
        streamInFlightRef.current = false;
        setSimSubmitting(false);
      }
    },
    [clearSimTimer, loadShipmentBundle, shipmentId]
  );

  const startLiveSimulation = useCallback(
    async (
      preset: Exclude<SimulationPreset, 'interactive'>,
      minTemp: number,
      maxTemp: number,
      options?: { ambientTemp?: number; delayMinutes?: number }
    ) => {
      if (streamInFlightRef.current) return;
      streamInFlightRef.current = true;
      try {
        clearSimTimer();
        setSimSubmitting(true);
        setErrorMessage(null);
        setApprovalError(null);
        setReplayBanner(null);
        setLatestSavedDecision(null);
        agentAnalysisReplayRef.current = null;
        setAgentAnalysis(null);
        setSimPreset(preset);
        setSimStepIndex(0);
        simAmbientOverrideRef.current =
          options?.ambientTemp !== undefined ? options.ambientTemp : null;

        // Start a clean empty interactive replay with configured boundaries & delay
        await frostwatchApi.startScenario({
          preset: 'interactive',
          min_temp_c: minTemp,
          max_temp_c: maxTemp,
          ambient_temp_c: options?.ambientTemp,
          delay_minutes: options?.delayMinutes,
        });
        setSimStatus('running');
        streamInFlightRef.current = false;
        await sendNextStreamPoint(preset, 0, minTemp, maxTemp);
      } catch (err) {
        streamInFlightRef.current = false;
        setSimSubmitting(false);
        setSimStatus('idle');
        setErrorMessage(extractApiErrorMessage(err));
      }
    },
    [clearSimTimer, sendNextStreamPoint]
  );

  useEffect(() => {
    if (simStatus !== 'running' || simPreset === 'interactive') {
      clearSimTimer();
      return;
    }
    if (simSubmitting) {
      return;
    }
    const minTemp = shipment?.min_temp ?? 2.0;
    const maxTemp = shipment?.max_temp ?? 8.0;
    const seq = STREAM_SEQUENCES[simPreset];
    if (simStepIndex >= seq.length) {
      setSimStatus('completed');
      return;
    }
    const id = setTimeout(() => {
      void sendNextStreamPoint(simPreset, simStepIndex, minTemp, maxTemp);
    }, 1100);
    simTimerRef.current = id;
    return () => clearTimeout(id);
  }, [
    simStatus,
    simPreset,
    simStepIndex,
    simSubmitting,
    shipment?.min_temp,
    shipment?.max_temp,
    clearSimTimer,
    sendNextStreamPoint,
  ]);

  const pauseSimulation = useCallback(() => {
    clearSimTimer();
    if (simStatus === 'running') {
      setSimStatus('paused');
    }
  }, [clearSimTimer, simStatus]);

  const resumeSimulation = useCallback(() => {
    if (simStatus === 'paused') {
      setSimStatus('running');
    }
  }, [simStatus]);

  const resetSimulation = useCallback(
    async (minTemp?: number, maxTemp?: number) => {
      clearSimTimer();
      setSimStatus('idle');
      setSimStepIndex(0);
      await replayFogScenario({
        preset: 'fog_delay',
        minTemp: minTemp ?? shipment?.min_temp ?? 2.0,
        maxTemp: maxTemp ?? shipment?.max_temp ?? 8.0,
      });
    },
    [clearSimTimer, replayFogScenario, shipment?.max_temp, shipment?.min_temp]
  );

  const submitManualSimulatedReading = useCallback(
    async (payload: {
      temp_c: number;
      ambient_c: number;
      min_temp_c?: number;
      max_temp_c?: number;
    }) => {
      if (manualSubmitInFlightRef.current) return null;
      manualSubmitInFlightRef.current = true;
      try {
        setSimSubmitting(true);
        setErrorMessage(null);
        const res = await frostwatchApi.ingestSimulatedReading(shipmentId, {
          ...payload,
          sensor_id: 'SIM-MANUAL-INPUT',
        });
        agentAnalysisReplayRef.current = null;
        setAgentAnalysis(null);
        await loadShipmentBundle(false);
        setReplayBanner(
          `Persisted manual SIMULATED reading (${res.reading.temp_c.toFixed(1)}°C) -> Risk Engine: ${res.assessment.risk_state}`
        );
        return res;
      } catch (err) {
        setErrorMessage(extractApiErrorMessage(err));
        return null;
      } finally {
        manualSubmitInFlightRef.current = false;
        setSimSubmitting(false);
      }
    },
    [loadShipmentBundle, shipmentId]
  );

  const saveConfiguredBoundaries = useCallback(
    async (minTempC: number, maxTempC: number) => {
      if (boundarySaveInFlightRef.current) return false;
      boundarySaveInFlightRef.current = true;
      try {
        setSimSubmitting(true);
        setErrorMessage(null);
        await frostwatchApi.updateBoundaries(shipmentId, {
          min_temp_c: minTempC,
          max_temp_c: maxTempC,
        });
        agentAnalysisReplayRef.current = null;
        setAgentAnalysis(null);
        await loadShipmentBundle(false);
        setReplayBanner(
          `Updated configured boundaries to ${minTempC.toFixed(1)}°C – ${maxTempC.toFixed(1)}°C.`
        );
        return true;
      } catch (err) {
        setErrorMessage(extractApiErrorMessage(err));
        return false;
      } finally {
        boundarySaveInFlightRef.current = false;
        setSimSubmitting(false);
      }
    },
    [loadShipmentBundle, shipmentId]
  );

  const triggerAiAnalysis = useCallback(
    async (workerQuestion?: string) => {
      if (analysisInFlightRef.current) return;
      analysisInFlightRef.current = true;
      try {
        setAnalyzing(true);
        setErrorMessage(null);
        const res = await frostwatchApi.analyzeShipment(shipmentId, workerQuestion);
        const normalized = normalizeAgentAnalysis(res?.analysis);
        agentAnalysisReplayRef.current =
          normalized?.replay_id ?? shipment?.active_replay_id ?? null;
        setAgentAnalysis(normalized);
      } catch (err) {
        setErrorMessage(extractApiErrorMessage(err));
      } finally {
        analysisInFlightRef.current = false;
        setAnalyzing(false);
      }
    },
    [shipmentId, shipment?.active_replay_id]
  );

  const submitApproval = useCallback(
    async (approvedBy: string, notes?: string): Promise<Decision | null> => {
      if (approvalInFlightRef.current) return null;
      if (!shipment?.active_replay_id || !selectedOption) {
        setApprovalError('Select a response option before submitting approval.');
        return null;
      }
      if (approvedBy.trim().length < 2) {
        setApprovalError('Approving health worker name/ID must be at least 2 characters.');
        return null;
      }

      approvalInFlightRef.current = true;
      try {
        setSubmittingDecision(true);
        setApprovalError(null);
        const saved = await frostwatchApi.approveDecision(shipment.shipment_id, {
          replay_id: shipment.active_replay_id,
          selected_option: selectedOption,
          approved_by: approvedBy.trim(),
          notes: notes?.trim() || undefined,
        });
        setLatestSavedDecision(saved.decision);
        const history = await frostwatchApi.getDecisions(shipment.shipment_id);
        setDecisions(Array.isArray(history?.decisions) ? history.decisions : []);
        return saved.decision;
      } catch (err) {
        setApprovalError(extractApiErrorMessage(err));
        return null;
      } finally {
        approvalInFlightRef.current = false;
        setSubmittingDecision(false);
      }
    },
    [shipment, selectedOption]
  );

  return {
    shipment,
    latestReading,
    readings,
    hardwareStatus,
    hardwareReadings,
    riskAssessment,
    responseOptions,
    agentAnalysis,
    decisions,
    selectedOption,
    setSelectedOption,
    loading,
    replaying,
    analyzing,
    submittingDecision,
    simSubmitting,
    simStatus,
    simPreset,
    setSimPreset,
    simStepIndex,
    errorMessage,
    setErrorMessage,
    approvalError,
    setApprovalError,
    replayBanner,
    setReplayBanner,
    latestSavedDecision,
    reloadDashboard: () => loadShipmentBundle(false),
    replayFogScenario,
    startLiveSimulation,
    pauseSimulation,
    resumeSimulation,
    resetSimulation,
    submitManualSimulatedReading,
    saveConfiguredBoundaries,
    triggerAiAnalysis,
    submitApproval,
  };
}
