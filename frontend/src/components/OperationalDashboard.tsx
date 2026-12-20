import React, { useEffect, useState } from 'react';
import { motion } from 'motion/react';
import {
  LayoutDashboard,
  Activity,
  Sparkles,
  Layers,
  FileClock,
  RotateCcw,
  Thermometer,
  Snowflake,
  Truck,
  Clock,
  MapPin,
  Info,
  TrendingDown,
  TrendingUp,
  Minus,
  AlertCircle,
  ShieldCheck,
  Clock3,
  AlertTriangle,
  CheckCircle2,
  HelpCircle,
  Compass,
  Search,
  ClipboardCheck,
  AlertOctagon,
  Navigation,
  PackagePlus,
  Check,
  Boxes,
  ListChecks,
  UserCheck,
  ArrowRight,
  Lock,
  RefreshCw,
  Sliders,
} from 'lucide-react';
import { SimulationRunStatus } from '../hooks/useFrostwatchDashboard';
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
import {
  formatISTDateTime,
  formatISTTime,
  formatOptionLabel,
} from '../utils/formatters';
import { SimulationCentrePanel } from './SimulationCentrePanel';

export type PortalTabId =
  | 'overview'
  | 'simulation'
  | 'monitoring'
  | 'ai-insights'
  | 'response-plans'
  | 'decision-history';

const PORTAL_TABS: {
  id: PortalTabId;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
}[] = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard },
  { id: 'simulation', label: 'Simulation Centre', icon: Sliders },
  { id: 'monitoring', label: 'Live Monitoring', icon: Activity },
  { id: 'ai-insights', label: 'AI Insights', icon: Sparkles },
  { id: 'response-plans', label: 'Response Plans', icon: Layers },
  { id: 'decision-history', label: 'Decision History', icon: FileClock },
];

interface OperationalDashboardProps {
  initialTab?: PortalTabId;
  shipment: Shipment | null;
  latestReading: Reading | null;
  readings: Reading[];
  riskAssessment: RiskAssessment | null;
  responseOptions: ResponseOption[];
  agentAnalysis: AgentAnalysisResult | null;
  decisions: Decision[];
  hardwareStatus?: HardwareStatus | null;
  hardwareReadings?: Reading[];
  selectedOption: ResponseOptionCode | null;
  onSelectOption: (code: ResponseOptionCode) => void;
  loading: boolean;
  replaying: boolean;
  analyzing: boolean;
  submittingDecision: boolean;
  simSubmitting: boolean;
  simStatus: SimulationRunStatus;
  simPreset: SimulationPreset;
  simStepIndex: number;
  errorMessage: string | null;
  approvalError: string | null;
  setApprovalError: (msg: string | null) => void;
  replayBanner: string | null;
  latestSavedDecision: Decision | null;
  onReplayScenario: (options?: {
    preset?: SimulationPreset;
    minTemp?: number;
    maxTemp?: number;
    ambientTemp?: number;
    delayMinutes?: number;
    varyAmbient?: boolean;
  }) => Promise<unknown>;
  onStartLiveSimulation: (
    preset: Exclude<SimulationPreset, 'interactive'>,
    minTemp: number,
    maxTemp: number,
    options?: { ambientTemp?: number; delayMinutes?: number }
  ) => Promise<void>;
  onPauseSimulation: () => void;
  onResumeSimulation: () => void;
  onResetSimulation: (minTemp?: number, maxTemp?: number) => Promise<void>;
  onSubmitManualSimulatedReading: (payload: {
    temp_c: number;
    ambient_c: number;
    min_temp_c?: number;
    max_temp_c?: number;
  }) => Promise<unknown>;
  onSaveBoundaries: (minTemp: number, maxTemp: number) => Promise<boolean>;
  onTriggerAnalysis: () => Promise<void>;
  onSubmitApproval: (approvedBy: string, notes?: string) => Promise<Decision | null>;
}

function getOptionVisualTheme(code: ResponseOptionCode): 'blue' | 'teal' | 'amber' {
  switch (code) {
    case 'WAIT_FOR_VAN':
      return 'blue';
    case 'DIVERT_TO_ALTERNATIVE_CLINIC':
      return 'teal';
    case 'SEND_BACKUP_EQUIPMENT':
    default:
      return 'amber';
  }
}

export const OperationalDashboard: React.FC<OperationalDashboardProps> = ({
  initialTab = 'overview',
  shipment,
  latestReading,
  readings,
  riskAssessment,
  responseOptions,
  agentAnalysis,
  decisions,
  hardwareStatus = null,
  hardwareReadings = [],
  selectedOption,
  onSelectOption,
  loading,
  replaying,
  analyzing,
  submittingDecision,
  simSubmitting,
  simStatus,
  simPreset,
  simStepIndex,
  errorMessage,
  approvalError,
  setApprovalError,
  replayBanner,
  latestSavedDecision,
  onReplayScenario,
  onStartLiveSimulation,
  onPauseSimulation,
  onResumeSimulation,
  onResetSimulation,
  onSubmitManualSimulatedReading,
  onSaveBoundaries,
  onTriggerAnalysis,
  onSubmitApproval,
}) => {
  const safeReadings = Array.isArray(readings) ? readings : [];
  const safeResponseOptions = Array.isArray(responseOptions) ? responseOptions : [];
  const safeDecisions = Array.isArray(decisions) ? decisions : [];
  const safeHardwareReadings = Array.isArray(hardwareReadings) ? hardwareReadings : [];

  const [activeTab, setActiveTab] = useState<PortalTabId>(initialTab);
  const [showAmbient, setShowAmbient] = useState<boolean>(true);
  const [hoveredIndex, setHoveredIndex] = useState<number | null>(null);
  const [visibleCount, setVisibleCount] = useState<number>(safeReadings.length || 9);
  const [isAnimatingReplay, setIsAnimatingReplay] = useState<boolean>(false);

  // Approval form state
  const [approverName, setApproverName] = useState('');
  const [operationalNotes, setOperationalNotes] = useState('');
  const [confirmed, setConfirmed] = useState(false);

  useEffect(() => {
    setActiveTab(initialTab);
  }, [initialTab]);

  useEffect(() => {
    if (!isAnimatingReplay) {
      setVisibleCount(safeReadings.length);
    }
  }, [safeReadings.length, isAnimatingReplay]);

  useEffect(() => {
    setConfirmed(false);
    setOperationalNotes('');
  }, [shipment?.active_replay_id]);

  useEffect(() => {
    if (!isAnimatingReplay || safeReadings.length === 0) return;

    const timer = window.setInterval(() => {
      setVisibleCount((prev) => {
        if (prev >= safeReadings.length) {
          setIsAnimatingReplay(false);
          return safeReadings.length;
        }
        const next = prev + 1;
        if (next >= safeReadings.length) {
          setIsAnimatingReplay(false);
        }
        return next;
      });
    }, 280);

    return () => window.clearInterval(timer);
  }, [isAnimatingReplay, safeReadings.length]);

  const handleReplayClick = async () => {
    setActiveTab('monitoring');
    setVisibleCount(1);
    setIsAnimatingReplay(true);
    const started = await onReplayScenario();
    if (!started) {
      setIsAnimatingReplay(false);
      setVisibleCount(safeReadings.length);
    }
  };

  const handleSaveDecision = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = approverName.trim();
    if (!selectedOption) {
      setApprovalError('Please select one of the three operational response plans.');
      return;
    }
    if (trimmed.length < 2) {
      setApprovalError(
        'Please enter the approving health worker name or staff ID (at least 2 characters).'
      );
      return;
    }
    if (!confirmed) {
      setApprovalError(
        'Please check the human confirmation box before persisting this decision.'
      );
      return;
    }

    const saved = await onSubmitApproval(trimmed, operationalNotes.trim() || undefined);
    if (saved) {
      setApproverName('');
      setOperationalNotes('');
      setConfirmed(false);
    }
  };

  const effectiveOptionCode: ResponseOptionCode =
    selectedOption ?? safeResponseOptions[0]?.option_code ?? 'SEND_BACKUP_EQUIPMENT';
  const activeOptionObj =
    safeResponseOptions.find((o) => o.option_code === effectiveOptionCode) ??
    safeResponseOptions[0] ??
    null;

  const visibleReadings = safeReadings.slice(0, Math.max(0, visibleCount));
  const lowerLimit = typeof shipment?.min_temp === 'number' ? shipment.min_temp : 2.0;
  const upperLimit = typeof shipment?.max_temp === 'number' ? shipment.max_temp : 8.0;
  const currentTemp = latestReading?.temp_c ?? riskAssessment?.current_temp_c ?? null;
  const ambientTemp = latestReading?.ambient_c ?? null;
  const distanceToLower = riskAssessment?.distance_to_min_c ?? null;

  // SVG Chart Calculations
  const width = 920;
  const height = 340;
  const pad = { top: 28, right: 28, bottom: 44, left: 54 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;

  const allPlotTemps = safeReadings.flatMap((r) =>
    showAmbient ? [r.temp_c, r.ambient_c] : [r.temp_c]
  );
  const yMin =
    allPlotTemps.length > 0
      ? Math.min(-4, Math.floor(Math.min(...allPlotTemps) - 1))
      : showAmbient
        ? -4
        : 0;
  const yMax =
    allPlotTemps.length > 0
      ? Math.max(10, Math.ceil(Math.max(...allPlotTemps, upperLimit) + 1))
      : 10;

  const yTicks: number[] = [];
  for (let t = Math.ceil(yMin / 2) * 2; t <= yMax; t += 2) {
    yTicks.push(t);
  }

  const totalCount = Math.max(safeReadings.length, 2);
  const xForIndex = (idx: number) =>
    safeReadings.length <= 1
      ? pad.left + plotW / 2
      : pad.left + (idx / (totalCount - 1)) * plotW;
  const yForTemp = (temp: number) =>
    pad.top + ((yMax - temp) / Math.max(1, yMax - yMin)) * plotH;

  const bandTop = yForTemp(upperLimit);
  const bandBottom = yForTemp(lowerLimit);

  const payloadPoints = visibleReadings.map((r, i) => ({
    x: xForIndex(i),
    y: yForTemp(r.temp_c),
    reading: r,
  }));

  const ambientPoints = visibleReadings.map((r, i) => ({
    x: xForIndex(i),
    y: yForTemp(r.ambient_c),
    reading: r,
  }));

  const buildPath = (pts: { x: number; y: number }[]) =>
    pts
      .map(
        (p, idx) =>
          `${idx === 0 ? 'M' : 'L'} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`
      )
      .join(' ');

  const payloadPath = buildPath(payloadPoints);
  const ambientPath = buildPath(ambientPoints);
  const payloadAreaPath =
    payloadPoints.length > 1
      ? `${payloadPath} L ${payloadPoints[payloadPoints.length - 1].x.toFixed(
          1
        )} ${(pad.top + plotH).toFixed(1)} L ${payloadPoints[0].x.toFixed(1)} ${(
          pad.top + plotH
        ).toFixed(1)} Z`
      : '';

  const activeHoverIdx =
    hoveredIndex !== null && hoveredIndex < visibleReadings.length
      ? hoveredIndex
      : null;
  const hoveredReading =
    activeHoverIdx !== null ? visibleReadings[activeHoverIdx] : null;

  // Thermal corridor gauge percentage
  const minScale = Math.min(-4, lowerLimit - 2);
  const maxScale = Math.max(10, upperLimit + 2);
  const pct = (val: number) =>
    Math.min(100, Math.max(0, ((val - minScale) / (maxScale - minScale)) * 100));
  const safeStartPct = pct(lowerLimit);
  const safeWidthPct = pct(upperLimit) - safeStartPct;
  const payloadPct = currentTemp !== null ? pct(currentTemp) : safeStartPct;

  const isRiskCritical =
    riskAssessment?.risk_state === 'Lower boundary excursion' ||
    riskAssessment?.risk_state === 'Upper boundary excursion';
  const isRiskHealthy = riskAssessment?.risk_state === 'Within configured range';

  const riskPillClass = isRiskCritical
    ? 'bg-[#FFE4E6] text-[#881337]'
    : isRiskHealthy
      ? 'bg-[#CCFBF1] text-[#0F766E]'
      : 'bg-[#FFFBEB] text-[#92400E]';

  const activeAgentAnalysis =
    agentAnalysis &&
    (!agentAnalysis.replay_id ||
      !shipment?.active_replay_id ||
      agentAnalysis.replay_id === shipment.active_replay_id)
      ? agentAnalysis
      : null;

  const isAgentConfigured =
    activeAgentAnalysis?.configured === true &&
    activeAgentAnalysis.status === 'completed';
  const isAgentError = activeAgentAnalysis?.status === 'error';

  const trend = riskAssessment?.temperature_trend;
  const hasValidTrendRate =
    trend !== undefined &&
    trend.direction !== 'insufficient_data' &&
    trend.rate_c_per_hour !== null &&
    trend.rate_c_per_hour !== undefined;
  const trendLabel = !trend
    ? 'Pending'
    : trend.direction === 'insufficient_data'
      ? 'Insufficient data'
      : riskAssessment?.is_stale
        ? `Historical (stale) ${trend.direction}`
        : trend.direction;
  const trendRateDisplay = hasValidTrendRate
    ? `${trend.rate_c_per_hour! >= 0 ? '+' : ''}${trend.rate_c_per_hour!.toFixed(2)}°C / hr`
    : 'Insufficient data';

  const dedupeNotes = (items: string[]): string[] => {
    const seen = new Set<string>();
    const result: string[] = [];
    for (const raw of items) {
      const normalized = raw.trim().toLowerCase().replace(/\s+/g, ' ');
      if (!normalized || seen.has(normalized)) continue;
      seen.add(normalized);
      result.push(raw);
    }
    return result;
  };

  const rawMissingInfo =
    isAgentConfigured &&
    Array.isArray(activeAgentAnalysis?.missing_information) &&
    activeAgentAnalysis.missing_information.length > 0
      ? activeAgentAnalysis.missing_information
      : (Array.isArray(riskAssessment?.missing_information)
          ? riskAssessment.missing_information
          : []);
  const dedupedAiMissingInfo = dedupeNotes(rawMissingInfo);
  const missingInfoNormalizedSet = new Set(
    dedupedAiMissingInfo.map((s) => s.trim().toLowerCase().replace(/\s+/g, ' '))
  );
  const dedupedAiLimitations = dedupeNotes(
    Array.isArray(activeAgentAnalysis?.uncertainty_and_limitations)
      ? activeAgentAnalysis.uncertainty_and_limitations
      : (Array.isArray(riskAssessment?.limitations)
          ? riskAssessment.limitations
          : [])
  ).filter(
    (s) => !missingInfoNormalizedSet.has(s.trim().toLowerCase().replace(/\s+/g, ' '))
  );

  const safeExcursions = Array.isArray(riskAssessment?.excursions_detected)
    ? riskAssessment.excursions_detected
    : [];
  const safeAvailableEvidence = Array.isArray(riskAssessment?.available_evidence)
    ? riskAssessment.available_evidence
    : [];
  const safeRiskMissingInfo = Array.isArray(riskAssessment?.missing_information)
    ? riskAssessment.missing_information
    : [];
  const safeRiskLimitations = Array.isArray(riskAssessment?.limitations)
    ? riskAssessment.limitations
    : [];
  const safeAgentFindings = Array.isArray(activeAgentAnalysis?.findings)
    ? activeAgentAnalysis.findings
    : [];
  const safeAgentEvidence = Array.isArray(activeAgentAnalysis?.evidence_retrieved)
    ? activeAgentAnalysis.evidence_retrieved
    : [];
  const safeAgentOptions = Array.isArray(activeAgentAnalysis?.recommended_options)
    ? activeAgentAnalysis.recommended_options
    : [];
  const safeAgentSetupSteps = Array.isArray(activeAgentAnalysis?.required_setup_steps)
    ? activeAgentAnalysis.required_setup_steps
    : [];

  const renderTrendIcon = () => {
    switch (riskAssessment?.temperature_trend.direction) {
      case 'warming':
        return <TrendingUp className="w-5 h-5 text-[#B45309]" />;
      case 'stable':
        return <Minus className="w-5 h-5 text-[#0D9488]" />;
      case 'cooling':
        return <TrendingDown className="w-5 h-5 text-[#2563EB]" />;
      case 'insufficient_data':
      default:
        return <HelpCircle className="w-5 h-5 text-[#D97706]" />;
    }
  };

  return (
    <section aria-labelledby="portal-heading" className="py-8 sm:py-10">
      <div className="max-w-[1280px] mx-auto px-4 sm:px-6 lg:px-8 space-y-4">
        {errorMessage && (
          <div
            role="alert"
            className="rounded-xl border-2 border-[#16263D] bg-[#FFF1F2] shadow-[4px_4px_0px_#E11D48] px-4 py-3 flex items-start gap-3 text-xs sm:text-sm text-[#881337]"
          >
            <AlertOctagon className="w-5 h-5 text-[#E11D48] shrink-0 mt-0.5" />
            <div>
              <div className="font-bold">Backend Communication Error</div>
              <p className="mt-0.5">{errorMessage}</p>
            </div>
          </div>
        )}

        {replayBanner && (
          <div
            role="status"
            className="rounded-xl border-2 border-[#16263D] bg-[#ECFDF5] shadow-[4px_4px_0px_#0D9488] px-4 py-3 flex items-start gap-3 text-xs sm:text-sm text-[#0F766E]"
          >
            <CheckCircle2 className="w-5 h-5 text-[#0D9488] shrink-0 mt-0.5" />
            <div>
              <div className="font-bold">Backend Telemetry Updated</div>
              <p className="mt-0.5">{replayBanner}</p>
            </div>
          </div>
        )}

        {/* Elevated Light-Blue Operations Portal */}
        <div className="bg-white rounded-2xl border-2 border-[#16263D] shadow-[7px_7px_0px_#2563EB] overflow-hidden">
          {/* Portal Top Context Bar + Source Separation Switcher */}
          <div className="bg-[#101B2D] text-white border-b-2 border-[#16263D] px-5 sm:px-7 py-4 flex flex-col xl:flex-row xl:items-center xl:justify-between gap-4">
            <div className="flex flex-wrap items-center gap-3">
              <h2
                id="portal-heading"
                className="font-display text-base sm:text-lg font-extrabold text-white tracking-tight"
              >
                Frostwatch Operations Portal
              </h2>
              <span className="font-mono text-xs font-bold px-2.5 py-0.5 rounded-md bg-[#2563EB] text-white border border-[#93C5FD]">
                {shipment?.shipment_id ?? 'FW-001'}
              </span>
              <span className="text-xs font-mono text-slate-300 hidden sm:inline">
                {shipment?.active_replay_id ?? 'Initializing...'}
              </span>
              <span className="font-mono text-[11px] font-bold px-2 py-0.5 rounded border bg-[#0F766E] text-[#CCFBF1] border-[#2DD4BF]/50">
                VIEW: SIMULATED
              </span>
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-[#FDE047] border border-[#16263D] text-[#16263D] text-xs font-extrabold uppercase tracking-wide whitespace-nowrap">
                {shipment ? shipment.status.replace(/_/g, ' ') : 'LOADING'}
              </span>
              <span
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border border-[#16263D] text-xs font-extrabold uppercase tracking-wide whitespace-nowrap ${riskPillClass}`}
              >
                {riskAssessment?.risk_state ?? 'Evaluating'}
              </span>
              <button
                type="button"
                onClick={() => void handleReplayClick()}
                disabled={replaying}
                className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-lg text-xs font-extrabold uppercase tracking-wide text-[#16263D] bg-[#BAE6FD] hover:bg-[#7DD3FC] disabled:opacity-60 border-2 border-[#16263D] shadow-[2px_2px_0px_#0D9488] transition-all cursor-pointer whitespace-nowrap focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white"
              >
                <RotateCcw
                  className={`w-3.5 h-3.5 ${
                    replaying || isAnimatingReplay ? 'animate-spin' : ''
                  }`}
                />
                <span>
                  {replaying
                    ? 'Starting Replay...'
                    : isAnimatingReplay
                      ? `Replaying (${visibleReadings.length}/${readings.length})`
                      : 'Replay Fog Scenario'}
                </span>
              </button>
            </div>
          </div>

          {/* Dashboard Navigation Tabs */}
          <div className="border-b-2 border-[#16263D] bg-white px-4 sm:px-7">
            <div
              role="tablist"
              aria-label="Operational dashboard sections"
              className="flex items-center gap-1.5 sm:gap-2 overflow-x-auto no-scrollbar py-2.5"
            >
              {PORTAL_TABS.map((tab) => {
                const Icon = tab.icon;
                const isActive = activeTab === tab.id;
                return (
                  <button
                    key={tab.id}
                    type="button"
                    role="tab"
                    id={`portal-tab-${tab.id}`}
                    aria-selected={isActive}
                    aria-controls={`portal-panel-${tab.id}`}
                    onClick={() => setActiveTab(tab.id)}
                    className={`relative inline-flex items-center gap-2 px-3.5 py-2 rounded-lg text-xs sm:text-sm font-bold transition-colors cursor-pointer whitespace-nowrap shrink-0 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#2563EB] ${
                      isActive
                        ? 'text-[#16263D]'
                        : 'text-[#5A718E] hover:text-[#16263D] hover:bg-[#F4F8FF]'
                    }`}
                  >
                    {isActive && (
                      <motion.span
                        layoutId="activeDashboardTab"
                        transition={{
                          type: 'spring',
                          stiffness: 420,
                          damping: 34,
                        }}
                        className="absolute inset-0 rounded-lg bg-[#BAE6FD] border-2 border-[#16263D] shadow-[2px_2px_0px_#16263D]"
                        aria-hidden="true"
                      />
                    )}
                    <Icon
                      className={`relative z-10 w-4 h-4 shrink-0 ${
                        isActive ? 'text-[#16263D]' : 'text-[#5A718E]'
                      }`}
                    />
                    <span className="relative z-10">{tab.label}</span>
                    {tab.id === 'decision-history' && (
                      <span
                        className={`relative z-10 inline-flex items-center justify-center min-w-[20px] h-5 px-1.5 rounded text-[11px] font-mono tabular-nums ${
                          isActive
                            ? 'bg-white text-[#16263D] border border-[#16263D]'
                            : 'bg-[#EDF4FF] text-[#4C627D]'
                        }`}
                      >
                        {safeDecisions.length}
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Active Tab Content Viewport */}
          <div className="p-5 sm:p-8 bg-[#F6FAFF]">
            {loading && !shipment ? (
              <div className="rounded-2xl border-2 border-[#D5E3F5] bg-white p-12 text-center space-y-2">
                <div className="font-display text-base font-bold text-[#16263D]">
                  Connecting to Frostwatch FastAPI Backend...
                </div>
                <p className="text-xs text-[#5A718E]">
                  Fetching shipment telemetry, deterministic risk evaluation, and persisted
                  audit history.
                </p>
              </div>
            ) : !shipment ? (
              <div className="rounded-2xl border-2 border-[#FECDD3] bg-[#FFF1F2] p-10 text-center space-y-3">
                <AlertOctagon className="w-8 h-8 text-[#E11D48] mx-auto" />
                <div className="font-display text-base font-bold text-[#881337]">
                  Unable to Load Shipment Telemetry
                </div>
                <p className="text-xs text-[#9F1239] max-w-md mx-auto">
                  {errorMessage ??
                    'Backend API did not return shipment data. Ensure FastAPI is running on port 8000.'}
                </p>
              </div>
            ) : (
              <>
                {/* TAB 1: OVERVIEW */}
                {activeTab === 'overview' && (
                  <motion.div
                    key="overview"
                    initial={{ opacity: 0, y: 8 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ duration: 0.22 }}
                    role="tabpanel"
                    id="portal-panel-overview"
                    aria-labelledby="portal-tab-overview"
                    className="space-y-6"
                  >
                    <div className="bg-white rounded-2xl border border-[#D5E3F5] p-5 sm:p-6 flex flex-col md:flex-row md:items-center md:justify-between gap-4">
                      <div className="space-y-1.5">
                        <div className="flex flex-wrap items-center gap-2 text-xs font-semibold uppercase tracking-wider text-[#5A718E]">
                          <span>Active Shipment</span>
                          <span aria-hidden="true">·</span>
                          <span className="font-mono text-[#2563EB]">
                            {shipment.shipment_id}
                          </span>
                          <span aria-hidden="true">·</span>
                          <span className="font-mono text-[#0F766E]">
                            DATA SOURCE: SIMULATED
                          </span>
                        </div>
                        <h3 className="font-display text-2xl font-bold text-[#16263D]">
                          {shipment.vaccine_type}
                        </h3>
                        <div className="flex items-center gap-2 text-sm text-[#4C627D]">
                          <MapPin className="w-4 h-4 text-[#0D9488] shrink-0" />
                          <span>Destination:</span>
                          <span className="font-medium text-[#16263D]">
                            {shipment.destination}
                          </span>
                        </div>
                      </div>

                      <div className="w-full md:w-72 rounded-xl bg-[#F4F8FF] border border-[#D5E3F5] p-3.5 space-y-2">
                        <div className="flex items-center justify-between text-xs">
                          <span className="font-medium text-[#4C627D]">
                            Configured Range
                          </span>
                          <span className="font-mono font-semibold text-[#0F766E] tabular-nums">
                            {lowerLimit.toFixed(1)}–{upperLimit.toFixed(1)}°C
                          </span>
                        </div>
                        <div className="relative h-2.5 rounded-full bg-[#E2ECF9] border border-[#D5E3F5] overflow-hidden">
                          <div
                            className="absolute top-0 bottom-0 bg-[#65BBAE]/45 border-x border-[#0D9488]"
                            style={{
                              left: `${safeStartPct}%`,
                              width: `${safeWidthPct}%`,
                            }}
                          />
                          <div
                            className="absolute top-0 bottom-0 w-1.5 -ml-[3px] bg-[#2563EB]"
                            style={{ left: `${payloadPct}%` }}
                          />
                        </div>
                        <div className="flex justify-between text-[10px] font-mono text-[#5A718E] tabular-nums">
                          <span>{minScale.toFixed(0)}°C</span>
                          <span className="text-[#0F766E]">
                            {lowerLimit.toFixed(1)}°C – {upperLimit.toFixed(1)}°C
                          </span>
                          <span>{maxScale.toFixed(0)}°C</span>
                        </div>
                      </div>
                    </div>

                    {/* 4 Multi-Hue KPI Cards */}
                    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                      <div className="bg-white rounded-xl border-2 border-[#16263D] shadow-[4px_4px_0px_#2563EB] p-5 flex flex-col justify-between gap-3">
                        <div className="flex items-center justify-between">
                          <span className="text-xs font-bold uppercase tracking-wider text-[#5A718E]">
                            Latest Temperature (SIMULATED)
                          </span>
                          <span className="w-8 h-8 rounded-lg bg-[#EFF6FF] border-2 border-[#16263D] text-[#2563EB] flex items-center justify-center">
                            <Thermometer className="w-4 h-4" />
                          </span>
                        </div>
                        <div>
                          <div className="font-mono tabular-nums text-3xl font-extrabold text-[#16263D]">
                            {currentTemp !== null ? `${currentTemp.toFixed(1)}°C` : '—'}
                          </div>
                          <p className="text-xs text-[#5A718E] mt-1">
                            Configured range: {lowerLimit.toFixed(1)}–{upperLimit.toFixed(1)}
                            °C
                          </p>
                        </div>
                      </div>

                      <div className="bg-white rounded-xl border-2 border-[#16263D] shadow-[4px_4px_0px_#0D9488] p-5 flex flex-col justify-between gap-3">
                        <div className="flex items-center justify-between">
                          <span className="text-xs font-bold uppercase tracking-wider text-[#5A718E]">
                            Ambient &amp; Source
                          </span>
                          <span className="w-8 h-8 rounded-lg bg-[#ECFDF5] border-2 border-[#16263D] text-[#0D9488] flex items-center justify-center">
                            <Snowflake className="w-4 h-4" />
                          </span>
                        </div>
                        <div>
                          <div className="font-mono tabular-nums text-3xl font-extrabold text-[#0F766E]">
                            {ambientTemp !== null ? `${ambientTemp.toFixed(1)}°C` : '—'}
                          </div>
                          <p className="text-xs text-[#5A718E] mt-1">
                            Source: {latestReading?.reading_source ?? 'SIMULATED (None)'}
                          </p>
                        </div>
                      </div>

                      <div className="bg-[#FFFBEB] rounded-xl border-2 border-[#16263D] shadow-[4px_4px_0px_#D97706] p-5 flex flex-col justify-between gap-3">
                        <div className="flex items-center justify-between">
                          <span className="text-xs font-bold uppercase tracking-wider text-[#92400E]">
                            Risk &amp; Status
                          </span>
                          <span className="w-8 h-8 rounded-lg bg-white text-[#B45309] border-2 border-[#16263D] flex items-center justify-center">
                            <Truck className="w-4 h-4" />
                          </span>
                        </div>
                        <div>
                          <div className="font-display text-base font-extrabold text-[#78350F]">
                            {riskAssessment?.risk_state ?? 'Pending'}
                          </div>
                          <p className="text-xs font-semibold text-[#92400E] mt-1 tabular-nums">
                            {shipment.status.replace(/_/g, ' ')} · {shipment.delay_minutes}m
                            delay
                          </p>
                        </div>
                      </div>

                      <div className="bg-white rounded-xl border-2 border-[#16263D] shadow-[4px_4px_0px_#4F46E5] p-5 flex flex-col justify-between gap-3">
                        <div className="flex items-center justify-between">
                          <span className="text-xs font-bold uppercase tracking-wider text-[#5A718E]">
                            Last Reading &amp; ETA
                          </span>
                          <span className="w-8 h-8 rounded-lg bg-[#EEF2FF] border-2 border-[#16263D] text-[#4F46E5] flex items-center justify-center">
                            <Clock className="w-4 h-4" />
                          </span>
                        </div>
                        <div>
                          <div className="font-mono tabular-nums text-xs sm:text-sm font-bold text-[#16263D] leading-snug">
                            {formatISTDateTime(latestReading?.timestamp)}
                          </div>
                          <p className="text-xs text-[#5A718E] mt-1">
                            ETA: {formatISTDateTime(shipment.eta)}
                          </p>
                        </div>
                      </div>
                    </div>

                    <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 bg-white rounded-2xl border border-[#D5E3F5] px-5 py-4">
                      <div className="flex items-start gap-2.5 text-xs text-[#4C627D]">
                        <Info className="w-4 h-4 text-[#2563EB] shrink-0 mt-0.5" />
                        <p>{shipment.storage_range_note}</p>
                      </div>
                      <button
                        type="button"
                        onClick={() => setActiveTab('monitoring')}
                        className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#2563EB] hover:text-[#1D4ED8] whitespace-nowrap cursor-pointer shrink-0"
                      >
                        <span>Inspect Live Monitoring</span>
                        <ArrowRight className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </motion.div>
                )}

                {/* TAB 2: SIMULATION CENTRE */}
                {activeTab === 'simulation' && (
                  <motion.div
                    key="simulation"
                    initial={{ opacity: 0, y: 8 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ duration: 0.22 }}
                    role="tabpanel"
                    id="portal-panel-simulation"
                    aria-labelledby="portal-tab-simulation"
                  >
                    <SimulationCentrePanel
                      shipment={shipment}
                      readings={safeReadings}
                      riskAssessment={riskAssessment}
                      simStatus={simStatus}
                      simPreset={simPreset}
                      simStepIndex={simStepIndex}
                      simSubmitting={simSubmitting}
                      onStartLiveSimulation={onStartLiveSimulation}
                      onRunFullScenario={onReplayScenario}
                      onPauseSimulation={onPauseSimulation}
                      onResumeSimulation={onResumeSimulation}
                      onResetSimulation={onResetSimulation}
                      onSubmitManualReading={onSubmitManualSimulatedReading}
                      onSaveBoundaries={onSaveBoundaries}
                      onOpenMonitoring={() => {
                        setActiveTab('monitoring');
                      }}
                    />
                  </motion.div>
                )}

                {/* TAB 3: LIVE MONITORING (CHART + HISTORICAL TABLE + DETERMINISTIC RISK) */}
                {activeTab === 'monitoring' && (
                  <motion.div
                    key="monitoring"
                    initial={{ opacity: 0, y: 8 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ duration: 0.22 }}
                    role="tabpanel"
                    id="portal-panel-monitoring"
                    aria-labelledby="portal-tab-monitoring"
                    className="space-y-6"
                  >
                    <div className="bg-white rounded-2xl border border-[#D5E3F5] p-5 sm:p-6">
                      <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4 pb-4 border-b border-[#EDF4FF]">
                        <div>
                          <div className="flex items-center gap-2.5 flex-wrap">
                            <h3 className="font-display text-lg font-bold text-[#16263D]">
                              Payload &amp; Ambient Temperature History (IST)
                            </h3>
                            <span className="font-mono text-[11px] font-bold px-2.5 py-0.5 rounded border bg-[#EDF4FF] text-[#3B6EC2] border-[#D5E3F5]">
                              SOURCE VIEW: SIMULATED
                              {latestReading?.reading_source
                                ? ` (${latestReading.reading_source})`
                                : ''}
                            </span>
                            {latestReading?.sensor_id && (
                              <span className="font-mono text-[11px] px-2 py-0.5 rounded bg-[#F4F8FF] text-[#16263D] border border-[#D5E3F5]">
                                SENSOR: {latestReading.sensor_id}
                              </span>
                            )}
                          </div>
                          <p className="text-xs sm:text-sm text-[#5A718E] mt-0.5">
                            {safeReadings.length} reading(s) · Shipment {shipment.shipment_id}{' '}
                            · Configured boundaries {lowerLimit.toFixed(1)}–
                            {upperLimit.toFixed(1)}°C
                          </p>
                        </div>

                        <div className="flex flex-wrap items-center gap-3">
                          <span
                            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium border ${
                              isAnimatingReplay
                                ? 'bg-[#EFF6FF] border-[#BFDBFE] text-[#1D4ED8]'
                                : riskAssessment?.is_stale
                                  ? 'bg-[#FFFBEB] border-[#FCD34D] text-[#92400E]'
                                  : 'bg-[#ECFDF5] border-[#A7F3D0] text-[#0F766E]'
                            }`}
                          >
                            <Clock3 className="w-3.5 h-3.5" />
                            <span>
                              {isAnimatingReplay
                                ? `Replaying (${visibleReadings.length}/${safeReadings.length})`
                                : riskAssessment?.is_stale
                                  ? `Freshness: ${riskAssessment.reading_age_minutes !== null ? `Stale (${riskAssessment.reading_age_minutes.toFixed(1)}m old)` : 'No data'}`
                                  : `Freshness: Current (${riskAssessment?.reading_age_minutes?.toFixed(1) ?? '0.0'}m)`}
                            </span>
                          </span>

                          <button
                            type="button"
                            role="switch"
                            aria-checked={showAmbient}
                            onClick={() => setShowAmbient((p) => !p)}
                            className="inline-flex items-center gap-2 px-3 py-1.5 rounded-xl border border-[#D5E3F5] bg-[#F4F8FF] hover:bg-[#E8F1FE] cursor-pointer transition-colors"
                          >
                            <span
                              className={`w-7 h-4 rounded-full p-0.5 transition-colors flex items-center ${
                                showAmbient ? 'bg-[#0D9488]' : 'bg-slate-300'
                              }`}
                            >
                              <span
                                className={`w-3 h-3 rounded-full bg-white transition-transform ${
                                  showAmbient ? 'translate-x-3' : 'translate-x-0'
                                }`}
                              />
                            </span>
                            <span className="text-xs font-semibold text-[#16263D]">
                              Show Ambient
                            </span>
                          </button>
                        </div>
                      </div>

                      {safeReadings.length === 0 ? (
                        <div className="my-6 rounded-xl border-2 border-dashed border-[#C5DAFA] bg-[#F4F8FF] p-10 text-center space-y-2">
                          <p className="font-display text-sm font-bold text-[#16263D]">
                            No SIMULATED readings available for {shipment.shipment_id}
                          </p>
                          <p className="text-xs text-[#5A718E] max-w-md mx-auto">
                            Use Simulation Centre or click Replay Fog Scenario to generate persisted SIMULATED readings.
                          </p>
                        </div>
                      ) : (
                        <>
                          {/* Chart Legend */}
                          <div className="flex flex-wrap items-center gap-5 pt-4 pb-2 text-xs text-[#5A718E]">
                            <div className="flex items-center gap-2">
                              <span className="w-3.5 h-1 rounded-full bg-[#2563EB]" />
                              <span className="font-medium text-[#16263D]">
                                Payload (°C)
                              </span>
                            </div>
                            {showAmbient && (
                              <div className="flex items-center gap-2">
                                <span className="w-3.5 h-0.5 border-t-2 border-dashed border-[#0D9488]" />
                                <span className="font-medium text-[#16263D]">
                                  Ambient (°C)
                                </span>
                              </div>
                            )}
                            <div className="flex items-center gap-2">
                              <span className="w-3.5 h-3 rounded-sm bg-[#CCFBF1]/70 border border-[#5EEAD4]" />
                              <span>
                                Configured Range ({lowerLimit.toFixed(1)}°C –{' '}
                                {upperLimit.toFixed(1)}°C)
                              </span>
                            </div>
                            <div className="flex items-center gap-2">
                              <span className="w-2.5 h-2.5 rounded-full bg-[#E11D48]" />
                              <span>Excursion</span>
                            </div>
                          </div>

                          {/* Interactive SVG Plot */}
                          <div className="relative w-full mt-1 select-none">
                            <svg
                              viewBox={`0 0 ${width} ${height}`}
                              className="w-full h-auto block"
                              role="img"
                              aria-label="Temperature monitoring chart showing payload and ambient readings"
                              onMouseLeave={() => setHoveredIndex(null)}
                            >
                              <defs>
                                <linearGradient
                                  id="lightPortalPayloadFill"
                                  x1="0"
                                  y1="0"
                                  x2="0"
                                  y2="1"
                                >
                                  <stop
                                    offset="0%"
                                    stopColor="#2563EB"
                                    stopOpacity="0.16"
                                  />
                                  <stop
                                    offset="100%"
                                    stopColor="#2563EB"
                                    stopOpacity="0.0"
                                  />
                                </linearGradient>
                              </defs>

                              <rect
                                x={pad.left}
                                y={bandTop}
                                width={plotW}
                                height={Math.max(0, bandBottom - bandTop)}
                                fill="#CCFBF1"
                                fillOpacity="0.52"
                              />

                              {yTicks.map((tick) => {
                                const y = yForTemp(tick);
                                const isBoundary =
                                  tick === lowerLimit || tick === upperLimit;
                                return (
                                  <g key={tick}>
                                    <line
                                      x1={pad.left}
                                      y1={y}
                                      x2={pad.left + plotW}
                                      y2={y}
                                      stroke={isBoundary ? '#0D9488' : '#E2ECFA'}
                                      strokeOpacity={isBoundary ? 0.65 : 0.85}
                                      strokeWidth={isBoundary ? 1.3 : 1}
                                      strokeDasharray={isBoundary ? '5 4' : undefined}
                                    />
                                    <text
                                      x={pad.left - 10}
                                      y={y + 4}
                                      textAnchor="end"
                                      className="fill-[#5A718E] text-[11px] font-mono tabular-nums"
                                    >
                                      {tick.toFixed(0)}°C
                                    </text>
                                  </g>
                                );
                              })}

                              <line
                                x1={pad.left}
                                y1={bandTop}
                                x2={pad.left + plotW}
                                y2={bandTop}
                                stroke="#E11D48"
                                strokeWidth={1.3}
                                strokeDasharray="5 4"
                              />
                              <line
                                x1={pad.left}
                                y1={bandBottom}
                                x2={pad.left + plotW}
                                y2={bandBottom}
                                stroke="#D97706"
                                strokeWidth={1.3}
                                strokeDasharray="5 4"
                              />

                              <text
                                x={pad.left + plotW - 6}
                                y={bandTop - 6}
                                textAnchor="end"
                                className="fill-[#9F1239] text-[10px] font-semibold tracking-wide"
                              >
                                MAX {upperLimit.toFixed(1)}°C
                              </text>
                              <text
                                x={pad.left + plotW - 6}
                                y={bandBottom - 6}
                                textAnchor="end"
                                className="fill-[#92400E] text-[10px] font-semibold tracking-wide"
                              >
                                MIN {lowerLimit.toFixed(1)}°C
                              </text>

                              {safeReadings.map((r, i) => {
                                const x = xForIndex(i);
                                const isHovered = activeHoverIdx === i;
                                return (
                                  <g key={r.reading_id}>
                                    <line
                                      x1={x}
                                      y1={pad.top}
                                      x2={x}
                                      y2={pad.top + plotH}
                                      stroke={isHovered ? '#2563EB' : '#EEF4FD'}
                                      strokeWidth={isHovered ? 1.4 : 1}
                                      strokeDasharray={isHovered ? '3 3' : undefined}
                                    />
                                    <text
                                      x={x}
                                      y={height - 14}
                                      textAnchor="middle"
                                      className={`text-[11px] font-mono tabular-nums ${
                                        isHovered
                                          ? 'fill-[#16263D] font-semibold'
                                          : 'fill-[#5A718E]'
                                      }`}
                                    >
                                      {formatISTTime(r.timestamp)}
                                    </text>
                                  </g>
                                );
                              })}

                              {payloadAreaPath && (
                                <path
                                  d={payloadAreaPath}
                                  fill="url(#lightPortalPayloadFill)"
                                />
                              )}

                              {showAmbient && ambientPoints.length > 0 && (
                                <g>
                                  <path
                                    d={ambientPath}
                                    fill="none"
                                    stroke="#0D9488"
                                    strokeWidth="2.4"
                                    strokeDasharray="6 4"
                                    strokeLinecap="round"
                                    strokeLinejoin="round"
                                  />
                                  {ambientPoints.map((pt, i) => (
                                    <g key={`amb-${pt.reading.reading_id}`}>
                                      <circle
                                        cx={pt.x}
                                        cy={pt.y}
                                        r={activeHoverIdx === i ? 5.5 : 4}
                                        fill="#FFFFFF"
                                        stroke="#0D9488"
                                        strokeWidth={2}
                                      />
                                      {(i === 0 || i === ambientPoints.length - 1) && (
                                        <text
                                          x={pt.x}
                                          y={pt.y + 16}
                                          textAnchor={
                                            i === ambientPoints.length - 1
                                              ? 'end'
                                              : 'start'
                                          }
                                          className="fill-[#0F766E] text-[11px] font-mono font-semibold tabular-nums"
                                        >
                                          {pt.reading.ambient_c.toFixed(1)}°C
                                        </text>
                                      )}
                                    </g>
                                  ))}
                                </g>
                              )}

                              {payloadPoints.length > 0 && (
                                <g>
                                  <path
                                    d={payloadPath}
                                    fill="none"
                                    stroke="#2563EB"
                                    strokeWidth="3.2"
                                    strokeLinecap="round"
                                    strokeLinejoin="round"
                                  />
                                  {payloadPoints.map((pt, i) => {
                                    const isLast = i === payloadPoints.length - 1;
                                    const isFirst = i === 0;
                                    const isBreach =
                                      pt.reading.temp_c < lowerLimit ||
                                      pt.reading.temp_c > upperLimit;
                                    const isAtLimit =
                                      Math.abs(pt.reading.temp_c - lowerLimit) < 1e-6 ||
                                      Math.abs(pt.reading.temp_c - upperLimit) < 1e-6;
                                    const strokeCol = isBreach
                                      ? '#E11D48'
                                      : isAtLimit
                                        ? '#D97706'
                                        : '#2563EB';
                                    return (
                                      <g key={`pay-${pt.reading.reading_id}`}>
                                        {(isLast || isBreach) && (
                                          <circle
                                            cx={pt.x}
                                            cy={pt.y}
                                            r={10}
                                            fill={strokeCol}
                                            fillOpacity="0.18"
                                          />
                                        )}
                                        <circle
                                          cx={pt.x}
                                          cy={pt.y}
                                          r={
                                            activeHoverIdx === i || isLast || isBreach
                                              ? 5.8
                                              : 4.2
                                          }
                                          fill={isLast || isBreach ? strokeCol : '#FFFFFF'}
                                          stroke={strokeCol}
                                          strokeWidth={2.5}
                                        />
                                        {(isFirst || isLast || isBreach || i % 2 === 0) && (
                                          <text
                                            x={pt.x}
                                            y={pt.y - 11}
                                            textAnchor={
                                              isLast
                                                ? 'end'
                                                : isFirst
                                                  ? 'start'
                                                  : 'middle'
                                            }
                                            className="fill-[#16263D] text-[11px] font-mono font-semibold tabular-nums"
                                          >
                                            {pt.reading.temp_c.toFixed(1)}°C
                                          </text>
                                        )}
                                      </g>
                                    );
                                  })}
                                </g>
                              )}

                              {visibleReadings.map((reading, i) => {
                                const colW = plotW / (totalCount - 1);
                                const xStart =
                                  i === 0 ? pad.left : xForIndex(i) - colW / 2;
                                const rectW =
                                  i === 0 || i === totalCount - 1
                                    ? colW / 2
                                    : colW;
                                return (
                                  <rect
                                    key={`hit-${reading.reading_id}`}
                                    x={xStart}
                                    y={pad.top}
                                    width={rectW}
                                    height={plotH}
                                    fill="transparent"
                                    className="cursor-crosshair"
                                    onMouseEnter={() => setHoveredIndex(i)}
                                    onClick={() => setHoveredIndex(i)}
                                  />
                                );
                              })}
                            </svg>

                            {hoveredReading && activeHoverIdx !== null && (
                              <div className="mt-2 sm:mt-0 sm:absolute sm:top-2 sm:right-3 bg-white/95 backdrop-blur-sm border border-[#D5E3F5] rounded-xl shadow-md px-3.5 py-2 text-xs pointer-events-none">
                                <div className="font-mono font-semibold text-[#16263D]">
                                  {formatISTDateTime(hoveredReading.timestamp)}
                                </div>
                                <div className="flex items-center gap-3 mt-1 tabular-nums">
                                  <span className="text-[#2563EB] font-medium">
                                    Payload: {hoveredReading.temp_c.toFixed(1)}°C
                                  </span>
                                  {showAmbient && (
                                    <span className="text-[#0D9488] font-medium">
                                      Ambient: {hoveredReading.ambient_c.toFixed(1)}°C
                                    </span>
                                  )}
                                </div>
                                <div className="text-[10px] font-mono text-[#5A718E] mt-1">
                                  Source: {hoveredReading.reading_source} · Sensor:{' '}
                                  {hoveredReading.sensor_id ?? 'N/A'}
                                </div>
                              </div>
                            )}
                          </div>
                        </>
                      )}

                      {/* 3 Monitoring Metric Tiles */}
                      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 mt-5 pt-5 border-t border-[#EDF4FF]">
                        <div className="rounded-xl bg-[#EFF6FF] border border-[#BFDBFE] px-4 py-3 flex items-center justify-between">
                          <div>
                            <div className="text-xs text-[#1D4ED8]">
                              Authoritative Temperature Trend
                            </div>
                            <div className="font-display font-bold text-[#16263D] mt-0.5 capitalize">
                              {trendLabel}
                              {hasValidTrendRate
                                ? ` (${trendRateDisplay})`
                                : ''}
                            </div>
                          </div>
                          {renderTrendIcon()}
                        </div>

                        <div className="rounded-xl bg-[#FFF1F2] border border-[#FECDD3] px-4 py-3 flex items-center justify-between">
                          <div>
                            <div className="text-xs text-[#9F1239]">
                              Distance to Lower Limit
                            </div>
                            <div className="font-mono tabular-nums font-bold text-[#881337] mt-0.5">
                              {distanceToLower !== null
                                ? `${distanceToLower.toFixed(1)}°C`
                                : '—'}
                            </div>
                          </div>
                          <AlertCircle className="w-5 h-5 text-[#E11D48]" />
                        </div>

                        <div className="rounded-xl bg-[#ECFDF5] border border-[#A7F3D0] px-4 py-3 flex items-center justify-between">
                          <div>
                            <div className="text-xs text-[#0F766E]">
                              Logged Excursions
                            </div>
                            <div className="font-mono tabular-nums font-bold text-[#16263D] mt-0.5">
                              {safeExcursions.length}
                            </div>
                          </div>
                          <ShieldCheck className="w-5 h-5 text-[#0D9488]" />
                        </div>
                      </div>
                    </div>

                    {/* Historical Reading Table (Backend Telemetry) */}
                    <div className="bg-white rounded-2xl border border-[#D5E3F5] p-5 sm:p-6">
                      <div className="flex flex-wrap items-center justify-between gap-2 pb-4 border-b border-[#EDF4FF]">
                        <div>
                          <h3 className="font-display text-base sm:text-lg font-bold text-[#16263D]">
                            Historical Reading Table (SIMULATED)
                          </h3>
                          <p className="text-xs text-[#5A718E]">
                            Persisted backend observations ordered newest first with
                            source type, sensor ID, and excursion markers.
                          </p>
                        </div>
                        <span className="font-mono text-xs font-bold px-3 py-1 rounded-full bg-[#EDF4FF] border border-[#D5E3F5] text-[#16263D]">
                          {safeReadings.length} reading(s)
                        </span>
                      </div>

                      {safeReadings.length === 0 ? (
                        <div className="py-8 text-center text-xs text-[#5A718E]">
                          No historical SIMULATED readings recorded yet.
                        </div>
                      ) : (
                        <div className="mt-4 overflow-x-auto">
                          <table className="w-full min-w-[700px] text-left border-collapse text-xs sm:text-sm">
                            <thead>
                              <tr className="border-b border-[#D5E3F5] text-[11px] font-semibold uppercase tracking-wider text-[#5A718E]">
                                <th className="py-2.5 pr-4">Timestamp (IST)</th>
                                <th className="py-2.5 px-4">Temperature</th>
                                <th className="py-2.5 px-4">Ambient</th>
                                <th className="py-2.5 px-4">Source Type</th>
                                <th className="py-2.5 px-4">Sensor ID</th>
                                <th className="py-2.5 px-4">Shipment ID</th>
                                <th className="py-2.5 pl-4">Status</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-[#EDF4FF]">
                              {[...safeReadings].reverse().map((r) => {
                                const isBelow = r.temp_c < lowerLimit - 1e-9;
                                const isAbove = r.temp_c > upperLimit + 1e-9;
                                const isAt =
                                  Math.abs(r.temp_c - lowerLimit) <= 1e-9 ||
                                  Math.abs(r.temp_c - upperLimit) <= 1e-9;
                                return (
                                  <tr key={r.reading_id} className="hover:bg-[#F4F8FF]">
                                    <td className="py-2.5 pr-4 font-mono text-xs text-[#16263D] whitespace-nowrap">
                                      {formatISTDateTime(r.timestamp)}
                                    </td>
                                    <td className="py-2.5 px-4 font-mono font-bold text-[#16263D]">
                                      {r.temp_c.toFixed(1)}°C
                                    </td>
                                    <td className="py-2.5 px-4 font-mono text-[#5A718E]">
                                      {r.ambient_c.toFixed(1)}°C
                                    </td>
                                    <td className="py-2.5 px-4">
                                      <span className="font-mono text-[10px] font-bold px-2 py-0.5 rounded border bg-[#EFF6FF] border-[#93C5FD] text-[#1D4ED8]">
                                        {r.reading_source}
                                      </span>
                                    </td>
                                    <td className="py-2.5 px-4 font-mono text-xs text-[#4C627D]">
                                      {r.sensor_id ?? 'SIMULATOR'}
                                    </td>
                                    <td className="py-2.5 px-4 font-mono text-xs text-[#2563EB]">
                                      {r.shipment_id}
                                    </td>
                                    <td className="py-2.5 pl-4">
                                      <span
                                        className={`font-mono text-[10px] font-bold px-2 py-0.5 rounded border ${
                                          isBelow || isAbove
                                            ? 'bg-[#FFF1F2] border-[#FECDD3] text-[#9F1239]'
                                            : isAt
                                              ? 'bg-[#FFFBEB] border-[#FCD34D] text-[#92400E]'
                                              : 'bg-[#ECFDF5] border-[#A7F3D0] text-[#0F766E]'
                                        }`}
                                      >
                                        {isBelow
                                          ? 'LOWER EXCURSION'
                                          : isAbove
                                            ? 'UPPER EXCURSION'
                                            : isAt
                                              ? 'AT BOUNDARY'
                                              : 'IN RANGE'}
                                      </span>
                                    </td>
                                  </tr>
                                );
                              })}
                            </tbody>
                          </table>
                        </div>
                      )}
                    </div>

                    {/* Deterministic Boundary Assessment Summary */}
                    {riskAssessment && (
                      <div className="bg-white rounded-2xl border border-[#D5E3F5] p-5 sm:p-6 space-y-5">
                        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                          <div>
                            <h3 className="font-display text-base sm:text-lg font-bold text-[#16263D]">
                              Deterministic Risk Assessment (SIMULATED)
                            </h3>
                            <p className="text-xs sm:text-sm text-[#5A718E]">
                              Python rule-based evaluation · Duration:{' '}
                              {riskAssessment.temperature_trend.observation_window_minutes !==
                              null
                                ? `${riskAssessment.temperature_trend.observation_window_minutes.toFixed(0)} min`
                                : '0 min'}{' '}
                              · Evaluated {formatISTDateTime(riskAssessment.evaluated_at)}
                            </p>
                          </div>
                          <span
                            className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-xl border text-xs font-bold self-start sm:self-auto ${
                              isRiskCritical
                                ? 'bg-[#FFF1F2] border-[#FECDD3] text-[#9F1239]'
                                : isRiskHealthy
                                  ? 'bg-[#ECFDF5] border-[#A7F3D0] text-[#0F766E]'
                                  : 'bg-[#FFFBEB] border-[#FCD34D] text-[#92400E]'
                            }`}
                          >
                            <AlertTriangle className="w-4 h-4 shrink-0" />
                            <span>{riskAssessment.risk_state}</span>
                          </span>
                        </div>

                        {safeExcursions.length > 0 && (
                          <div className="rounded-xl bg-[#FFF1F2] border border-[#FECDD3] p-4 space-y-2">
                            <div className="text-xs font-bold uppercase tracking-wide text-[#9F1239]">
                              Detected Temperature Excursions ({safeExcursions.length})
                            </div>
                            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
                              {safeExcursions.map((exc) => (
                                <div
                                  key={exc.reading_id}
                                  className="rounded-lg bg-white border border-[#FECDD3] px-3 py-2 text-xs"
                                >
                                  <div className="font-mono font-bold text-[#9F1239]">
                                    {exc.temp_c.toFixed(1)}°C ({exc.boundary_type} breach
                                    by {exc.breach_magnitude_c.toFixed(1)}°C)
                                  </div>
                                  <div className="text-[11px] text-[#5A718E]">
                                    Limit: {exc.configured_limit_c.toFixed(1)}°C ·{' '}
                                    {formatISTDateTime(exc.timestamp)}
                                  </div>
                                </div>
                              ))}
                            </div>
                          </div>
                        )}

                        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                          <div className="rounded-xl bg-[#ECFDF5]/65 border border-[#A7F3D0] p-4">
                            <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wide text-[#0F766E] mb-2.5">
                              <CheckCircle2 className="w-4 h-4" />
                              <span>What the System Knows (Evidence &amp; Explanation)</span>
                            </div>
                            <ul className="space-y-2 text-xs sm:text-sm text-[#16263D]">
                              {safeAvailableEvidence.map((item, idx) => (
                                <li key={idx} className="flex items-start gap-2">
                                  <span className="w-1.5 h-1.5 rounded-full bg-[#0D9488] mt-2 shrink-0" />
                                  <span>{item}</span>
                                </li>
                              ))}
                            </ul>
                          </div>

                          <div className="rounded-xl bg-[#FFFBEB] border border-[#FDE68A] p-4">
                            <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wide text-[#92400E] mb-2.5">
                              <HelpCircle className="w-4 h-4" />
                              <span>Missing Information &amp; Limitations</span>
                            </div>
                            <ul className="space-y-2 text-xs sm:text-sm text-[#16263D]">
                              {dedupeNotes(safeRiskMissingInfo).map(
                                (item, idx) => (
                                  <li key={`miss-${idx}`} className="flex items-start gap-2">
                                    <span className="w-1.5 h-1.5 rounded-full bg-[#D97706] mt-2 shrink-0" />
                                    <span>{item}</span>
                                  </li>
                                )
                              )}
                              {(() => {
                                const missSet = new Set(
                                  safeRiskMissingInfo.map((s) =>
                                    s.trim().toLowerCase().replace(/\s+/g, ' ')
                                  )
                                );
                                return dedupeNotes(safeRiskLimitations)
                                  .filter(
                                    (s) =>
                                      !missSet.has(
                                        s.trim().toLowerCase().replace(/\s+/g, ' ')
                                      )
                                  )
                                  .map((item, idx) => (
                                    <li
                                      key={`lim-${idx}`}
                                      className="flex items-start gap-2 text-[#5A718E]"
                                    >
                                      <span className="w-1.5 h-1.5 rounded-full bg-[#68788C] mt-2 shrink-0" />
                                      <span>{item}</span>
                                    </li>
                                  ));
                              })()}
                            </ul>
                          </div>
                        </div>
                      </div>
                    )}

                    {/* Physical Hardware Sensor Status (Strictly Separated from SIMULATED data) */}
                    <div className="bg-white rounded-2xl border border-[#D5E3F5] p-5 sm:p-6 space-y-4">
                      <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-[#EDF4FF]">
                        <div>
                          <h3 className="font-display text-base sm:text-lg font-bold text-[#16263D]">
                            Physical Hardware Sensor Channel (HARDWARE)
                          </h3>
                          <p className="text-xs text-[#5A718E]">
                            Real physical probe telemetry kept strictly separate from
                            simulated scenario replays and never merged into scenario trends.
                          </p>
                        </div>
                        <span
                          className={`font-mono text-xs font-bold px-3 py-1 rounded-full border uppercase ${
                            hardwareStatus?.status_label === 'CONNECTED'
                              ? 'bg-[#ECFDF5] border-[#A7F3D0] text-[#0F766E]'
                              : hardwareStatus?.status_label === 'STALE'
                                ? 'bg-[#FFFBEB] border-[#FCD34D] text-[#92400E]'
                                : 'bg-[#F1F5F9] border-[#CBD5E1] text-[#475569]'
                          }`}
                        >
                          Hardware: {hardwareStatus?.status_label ?? 'DISCONNECTED'}
                        </span>
                      </div>

                      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
                        <div className="rounded-xl bg-[#F8FAFC] border border-[#E2E8F0] p-3">
                          <div className="text-[#5A718E]">Latest Hardware Reading</div>
                          <div className="font-mono font-bold text-sm text-[#16263D] mt-0.5">
                            {hardwareStatus?.latest_temp_c !== null &&
                            hardwareStatus?.latest_temp_c !== undefined
                              ? `${hardwareStatus.latest_temp_c.toFixed(1)}°C`
                              : safeHardwareReadings.length > 0
                                ? `${safeHardwareReadings[0].temp_c.toFixed(1)}°C`
                                : 'No hardware data'}
                          </div>
                        </div>
                        <div className="rounded-xl bg-[#F8FAFC] border border-[#E2E8F0] p-3">
                          <div className="text-[#5A718E]">Last Seen (IST)</div>
                          <div className="font-mono font-bold text-sm text-[#16263D] mt-0.5">
                            {hardwareStatus?.last_reading_at
                              ? formatISTDateTime(hardwareStatus.last_reading_at)
                              : 'Never'}
                          </div>
                        </div>
                        <div className="rounded-xl bg-[#F8FAFC] border border-[#E2E8F0] p-3">
                          <div className="text-[#5A718E]">Sensor ID &amp; Freshness</div>
                          <div className="font-mono font-bold text-sm text-[#16263D] mt-0.5">
                            {hardwareStatus?.sensor_id ?? 'None'}{' '}
                            {hardwareStatus?.freshness_minutes !== null &&
                            hardwareStatus?.freshness_minutes !== undefined
                              ? `(${hardwareStatus.freshness_minutes.toFixed(0)}m ago)`
                              : ''}
                          </div>
                        </div>
                        <div className="rounded-xl bg-[#F8FAFC] border border-[#E2E8F0] p-3">
                          <div className="text-[#5A718E]">Persisted Hardware Points</div>
                          <div className="font-mono font-bold text-sm text-[#16263D] mt-0.5">
                            {safeHardwareReadings.length} reading(s)
                          </div>
                        </div>
                      </div>
                    </div>
                  </motion.div>
                )}

                {/* TAB 4: AI INSIGHTS */}
                {activeTab === 'ai-insights' && (
                  <motion.div
                    key="ai-insights"
                    initial={{ opacity: 0, y: 8 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ duration: 0.22 }}
                    role="tabpanel"
                    id="portal-panel-ai-insights"
                    aria-labelledby="portal-tab-ai-insights"
                    className="rounded-2xl bg-gradient-to-br from-[#EEF2FF] via-[#F5F3FF] to-[#E0F2FE]/70 border border-[#C7D2FE] p-5 sm:p-7 space-y-5"
                  >
                    <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4 pb-5 border-b border-[#C7D2FE]/70">
                      <div>
                        <h3 className="font-display text-xl font-bold text-[#1E1B4B]">
                          Frostwatch AI Insights (
                          {activeAgentAnalysis?.provider ?? 'Strands Agents + Groq API'})
                        </h3>
                        <p className="text-sm text-[#4338CA] mt-0.5">
                          Distinct AI interpretation layer · Deterministic risk findings
                          remain authoritative
                        </p>
                      </div>
                      <div className="flex flex-wrap items-center gap-2.5 self-start md:self-auto">
                        <div
                          className={`inline-flex items-center gap-2 px-3.5 py-2 rounded-xl border text-xs font-semibold ${
                            isAgentError
                              ? 'bg-[#FFF1F2] border-[#FECDD3] text-[#9F1239]'
                              : 'bg-white border-[#C7D2FE] text-[#3730A3]'
                          }`}
                        >
                          <Compass
                            className={`w-4 h-4 ${
                              isAgentError ? 'text-[#E11D48]' : 'text-[#4F46E5]'
                            }`}
                          />
                          <span>
                            {isAgentConfigured
                              ? 'Strands Agent Active'
                              : isAgentError
                                ? `AI Error (${activeAgentAnalysis?.analysis_status ?? 'error'})`
                                : activeAgentAnalysis
                                  ? 'AI Analysis Not Configured'
                                  : 'On-Demand AI Ready'}
                          </span>
                        </div>
                        <button
                          type="button"
                          onClick={() => void onTriggerAnalysis()}
                          disabled={analyzing}
                          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-[#4F46E5] hover:bg-[#4338CA] disabled:opacity-60 text-xs font-semibold text-white cursor-pointer transition-colors"
                        >
                          <RefreshCw
                            className={`w-3.5 h-3.5 ${analyzing ? 'animate-spin' : ''}`}
                          />
                          <span>
                            {analyzing ? 'Analyzing with Groq...' : 'Run AI Analysis'}
                          </span>
                        </button>
                      </div>
                    </div>

                    {(riskAssessment?.is_stale ||
                      activeAgentAnalysis?.analysis_status === 'insufficient_data' ||
                      !hasValidTrendRate) && (
                      <div
                        role="status"
                        className="rounded-xl border border-[#F59E0B] bg-[#FFFBEB] px-4 py-3 flex items-start gap-2.5 text-xs text-[#92400E]"
                      >
                        <AlertTriangle className="w-4 h-4 text-[#D97706] shrink-0 mt-0.5" />
                        <div>
                          <span className="font-bold">
                            {riskAssessment?.is_stale
                              ? 'Stale Telemetry Notice: '
                              : 'Insufficient Trend Data Notice: '}
                          </span>
                          <span>
                            {riskAssessment?.is_stale
                              ? `Latest simulated reading is ${
                                  riskAssessment.reading_age_minutes?.toFixed(1) ?? 'N/A'
                                } minutes old (historical). Start or advance a fresh replay before relying on this analysis as current.`
                              : 'At least 2 active-replay readings spanning >= 2 minutes are required before an authoritative cooling/warming rate can be established.'}
                          </span>
                        </div>
                      </div>
                    )}

                    <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
                      <div
                        className={`lg:col-span-5 rounded-xl border p-5 space-y-3 ${
                          isAgentError
                            ? 'bg-[#FFF1F2] border-[#FECDD3]'
                            : 'bg-white border-[#DDD6FE]'
                        }`}
                      >
                        <h4
                          className={`text-xs font-bold uppercase tracking-wider ${
                            isAgentError ? 'text-[#9F1239]' : 'text-[#4F46E5]'
                          }`}
                        >
                          {isAgentConfigured
                            ? `AI Findings (${activeAgentAnalysis?.provider ?? 'Strands Agents + Groq API'})`
                            : isAgentError
                              ? `AI Analysis Error${
                                  activeAgentAnalysis?.analysis_status
                                    ? ` — ${activeAgentAnalysis.analysis_status}`
                                    : ''
                                }`
                              : activeAgentAnalysis
                                ? 'AI Analysis Status — Not Configured'
                                : 'AI Analysis — On-Demand Trigger'}
                        </h4>
                        <p
                          className={`text-sm leading-relaxed ${
                            isAgentError ? 'text-[#881337]' : 'text-[#16263D]'
                          }`}
                        >
                          {isAgentConfigured && safeAgentFindings.length > 0
                            ? safeAgentFindings.join(' ')
                            : activeAgentAnalysis?.message ??
                              'Click Run AI Analysis to invoke Strands Agents + Groq API on the current active replay evidence.'}
                        </p>
                        {isAgentConfigured && activeAgentAnalysis?.ai_interpretation && (
                          <p className="text-xs text-[#4C627D] leading-relaxed pt-2 border-t border-[#EEF2FF]">
                            {activeAgentAnalysis.ai_interpretation}
                          </p>
                        )}
                        {isAgentConfigured && activeAgentAnalysis?.model_id && (
                          <p className="text-[11px] font-mono text-[#5A718E]">
                            Model: {activeAgentAnalysis.model_id} · Replay:{' '}
                            {activeAgentAnalysis.replay_id ?? shipment.active_replay_id}
                          </p>
                        )}
                        {!isAgentConfigured &&
                          !isAgentError &&
                          safeAgentSetupSteps.length > 0 && (
                            <ul className="space-y-1.5 pt-2 border-t border-[#EEF2FF] text-xs text-[#4C627D]">
                              {safeAgentSetupSteps.map((step, i) => (
                                <li key={i} className="flex items-start gap-2">
                                  <span className="text-[#4F46E5] font-bold">•</span>
                                  <span>{step}</span>
                                </li>
                              ))}
                            </ul>
                          )}
                        {activeAgentAnalysis?.evaluated_at && (
                          <p className="text-[11px] font-mono text-[#5A718E]">
                            Status: {activeAgentAnalysis.status} · Checked{' '}
                            {formatISTDateTime(activeAgentAnalysis.evaluated_at)}
                          </p>
                        )}
                      </div>

                      <div className="lg:col-span-7 bg-white rounded-xl border border-[#DDD6FE] p-5 space-y-4">
                        <div>
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <h4 className="text-xs font-bold uppercase tracking-wider text-[#4F46E5]">
                              Deterministic Evidence Considered (Separate from AI)
                            </h4>
                            <span className="font-mono text-[10px] px-2 py-0.5 rounded bg-[#EEF2FF] text-[#4338CA] border border-[#C7D2FE]">
                              SIMULATED · {shipment.active_replay_id}
                            </span>
                          </div>
                          <p className="text-sm text-[#16263D] leading-relaxed mt-2">
                            {isAgentConfigured &&
                            activeAgentAnalysis?.temperature_trend_explanation
                              ? activeAgentAnalysis.temperature_trend_explanation
                              : riskAssessment
                                ? `Deterministic Python evaluation classifies ${shipment.shipment_id} (SIMULATED, replay ${shipment.active_replay_id}) as "${riskAssessment.risk_state}" from ${riskAssessment.reading_count} persisted reading(s).`
                                : 'Awaiting deterministic risk assessment.'}
                          </p>
                          {isAgentConfigured && activeAgentAnalysis?.delay_analysis && (
                            <p className="text-xs text-[#4C627D] leading-relaxed mt-2">
                              {activeAgentAnalysis.delay_analysis}
                            </p>
                          )}
                          {isAgentConfigured && safeAgentEvidence.length > 0 && (
                              <ul className="mt-2 space-y-1 text-xs text-[#4C627D]">
                                {safeAgentEvidence.map((fact, idx) => (
                                  <li key={idx}>• {fact}</li>
                                ))}
                              </ul>
                            )}
                        </div>
                        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-2 border-t border-[#EEF2FF]">
                          <div className="rounded-lg bg-[#F4F8FF] border border-[#D5E3F5] p-3">
                            <div className="text-[11px] font-medium text-[#5A718E]">
                              Authoritative Linear Rate
                            </div>
                            <div className="font-mono text-sm font-bold text-[#16263D] mt-0.5">
                              {trendRateDisplay}
                            </div>
                            <p className="text-[11px] text-[#5A718E] mt-1 leading-snug capitalize">
                              Direction: {trendLabel}
                            </p>
                          </div>

                          <div className="rounded-lg bg-[#F4F8FF] border border-[#D5E3F5] p-3">
                            <div className="text-[11px] font-medium text-[#5A718E]">
                              Lower Boundary Margin
                            </div>
                            <div className="font-mono text-sm font-bold text-[#16263D] mt-0.5">
                              {distanceToLower !== null
                                ? `${distanceToLower.toFixed(1)}°C Buffer`
                                : '—'}
                            </div>
                            <p className="text-[11px] text-[#5A718E] mt-1 leading-snug">
                              State: {riskAssessment?.risk_state ?? 'Pending'}
                            </p>
                          </div>

                          <div className="rounded-lg bg-[#F4F8FF] border border-[#D5E3F5] p-3">
                            <div className="text-[11px] font-medium text-[#5A718E]">
                              Telemetry Freshness
                            </div>
                            <div className="font-mono text-sm font-bold text-[#16263D] mt-0.5">
                              {riskAssessment?.is_stale ? 'Stale' : 'Current'}
                            </div>
                            <p className="text-[11px] text-[#5A718E] mt-1 leading-snug">
                              Age:{' '}
                              {riskAssessment?.reading_age_minutes !== null &&
                              riskAssessment?.reading_age_minutes !== undefined
                                ? `${riskAssessment.reading_age_minutes.toFixed(1)} min`
                                : 'Unavailable'}
                            </p>
                          </div>
                        </div>
                      </div>
                    </div>

                    <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
                      <div className="bg-white rounded-xl border border-[#DDD6FE] p-5">
                        <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-[#3730A3] mb-3">
                          <Search className="w-4 h-4" />
                          <span>Uncertainties &amp; Missing Information</span>
                        </div>
                        <ul className="space-y-2 text-sm text-[#16263D]">
                          {dedupedAiMissingInfo.map((item, idx) => (
                            <li key={idx} className="flex items-start gap-2.5">
                              <span className="w-1.5 h-1.5 rounded-full bg-[#4F46E5] mt-2 shrink-0" />
                              <span>{item}</span>
                            </li>
                          ))}
                        </ul>
                      </div>

                      <div className="bg-white rounded-xl border border-[#BFDBFE] p-5 flex flex-col justify-between gap-4">
                        <div>
                          <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-[#1D4ED8] mb-2.5">
                            <ClipboardCheck className="w-4 h-4" />
                            <span>Recommended Next Steps</span>
                          </div>
                          {isAgentConfigured && safeAgentOptions.length > 0 ? (
                            <ul className="space-y-1.5 text-sm text-[#16263D]">
                              {safeAgentOptions.map((opt, idx) => (
                                <li key={idx}>• {opt}</li>
                              ))}
                            </ul>
                          ) : (
                            <p className="text-sm text-[#16263D] leading-relaxed">
                              {activeAgentAnalysis
                                ? 'AI-ranked recommendations are currently unavailable. Proceed to Response Plans to review backend operational options with human verification.'
                                : 'Click Run AI Analysis above to generate Groq operational recommendations, or proceed to Response Plans to review backend options with human verification.'}
                            </p>
                          )}
                        </div>
                        <button
                          type="button"
                          onClick={() => setActiveTab('response-plans')}
                          className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#2563EB] hover:text-[#1D4ED8] cursor-pointer self-start"
                        >
                          <span>Compare Response Plans</span>
                          <ArrowRight className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>

                    <div className="rounded-xl bg-[#FFFBEB] border border-[#FCD34D] p-4 sm:p-5 flex flex-col lg:flex-row gap-4">
                      <div className="lg:w-5/12">
                        <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wide text-[#92400E]">
                          <AlertOctagon className="w-4 h-4" />
                          <span>Non-Medical Advisory Boundary</span>
                        </div>
                        <p className="text-xs sm:text-sm text-[#78350F] mt-1.5 leading-relaxed">
                          {activeAgentAnalysis?.safety_notice ??
                            'Decision-support only. It never determines vaccine viability or authorizes dose administration or discard.'}
                        </p>
                      </div>
                      <div className="lg:w-7/12 lg:border-l lg:border-[#FDE68A] lg:pl-4">
                        <div className="text-xs font-bold uppercase tracking-wide text-[#92400E] mb-1.5">
                          Guardrails &amp; Limitations
                        </div>
                        <ul className="space-y-1 text-xs text-[#78350F]">
                          {dedupedAiLimitations.map((req, idx) => (
                            <li key={idx} className="flex items-start gap-2">
                              <span className="mt-1">•</span>
                              <span>{req}</span>
                            </li>
                          ))}
                        </ul>
                      </div>
                    </div>
                  </motion.div>
                )}

                {/* TAB 6: RESPONSE PLANS */}
                {activeTab === 'response-plans' && (
                  <motion.div
                    key="response-plans"
                    initial={{ opacity: 0, y: 8 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ duration: 0.22 }}
                    role="tabpanel"
                    id="portal-panel-response-plans"
                    aria-labelledby="portal-tab-response-plans"
                    className="space-y-6"
                  >
                    <div className="grid grid-cols-1 lg:grid-cols-3 gap-5 items-stretch">
                      {safeResponseOptions.map((opt) => {
                        const isSelected = effectiveOptionCode === opt.option_code;
                        const theme = getOptionVisualTheme(opt.option_code);
                        const Icon =
                          opt.option_code === 'WAIT_FOR_VAN'
                            ? Clock
                            : opt.option_code === 'DIVERT_TO_ALTERNATIVE_CLINIC'
                              ? Navigation
                              : PackagePlus;

                        const themeClasses =
                          theme === 'blue'
                            ? {
                                card: isSelected
                                  ? 'border-[#2563EB] ring-2 ring-[#BFDBFE]'
                                  : 'border-[#D5E3F5]',
                                head: 'bg-[#EFF6FF] border-b border-[#DBEAFE]',
                                badge:
                                  'bg-white text-[#1D4ED8] border border-[#BFDBFE]',
                                btn: isSelected
                                  ? 'bg-[#2563EB] text-white border-[#2563EB]'
                                  : 'bg-white text-[#1D4ED8] border-[#BFDBFE] hover:bg-[#EFF6FF]',
                              }
                            : theme === 'teal'
                              ? {
                                  card: isSelected
                                    ? 'border-[#0D9488] ring-2 ring-[#99F6E4]'
                                    : 'border-[#D5E3F5]',
                                  head: 'bg-[#ECFDF5] border-b border-[#CCFBF1]',
                                  badge:
                                    'bg-white text-[#0F766E] border border-[#99F6E4]',
                                  btn: isSelected
                                    ? 'bg-[#0D9488] text-white border-[#0D9488]'
                                    : 'bg-white text-[#0F766E] border-[#99F6E4] hover:bg-[#ECFDF5]',
                                }
                              : {
                                  card: isSelected
                                    ? 'border-[#D97706] ring-2 ring-[#FDE68A]'
                                    : 'border-[#D5E3F5]',
                                  head: 'bg-[#FFFBEB] border-b border-[#FDE68A]',
                                  badge:
                                    'bg-white text-[#92400E] border border-[#FCD34D]',
                                  btn: isSelected
                                    ? 'bg-[#B45309] text-white border-[#B45309]'
                                    : 'bg-white text-[#92400E] border-[#FCD34D] hover:bg-[#FFFBEB]',
                                };

                        return (
                          <article
                            key={opt.option_code}
                            className={`bg-white rounded-2xl border overflow-hidden flex flex-col transition-all ${themeClasses.card}`}
                          >
                            <div className={`p-5 ${themeClasses.head}`}>
                              <div className="flex items-start justify-between gap-2">
                                <span className="w-9 h-9 rounded-xl bg-white border border-[#D5E3F5] flex items-center justify-center text-[#16263D]">
                                  <Icon className="w-4 h-4" />
                                </span>
                                <span
                                  className={`text-[11px] font-semibold px-2.5 py-1 rounded-full ${themeClasses.badge}`}
                                >
                                  {opt.estimated_response_time}
                                </span>
                              </div>
                              <h3 className="font-display text-lg font-bold text-[#16263D] mt-3.5">
                                {opt.title}
                              </h3>
                              <p className="text-xs sm:text-sm text-[#4C627D] mt-1.5 leading-relaxed">
                                {opt.explanation}
                              </p>
                            </div>

                            <div className="p-5 flex-1 flex flex-col gap-3">
                              <div className="rounded-xl bg-[#F4F8FF] border border-[#DCE8FA] p-3.5">
                                <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-[#16263D] mb-1.5">
                                  <Boxes className="w-3.5 h-3.5 text-[#2563EB]" />
                                  <span>Required Resources</span>
                                </div>
                                <ul className="space-y-1 text-xs text-[#4C627D]">
                                  {(Array.isArray(opt.required_resources)
                                    ? opt.required_resources
                                    : []
                                  ).map((r, i) => (
                                    <li key={i} className="flex gap-2">
                                      <span>•</span>
                                      <span>{r}</span>
                                    </li>
                                  ))}
                                </ul>
                              </div>

                              <div className="rounded-xl bg-[#F4F8FF] border border-[#DCE8FA] p-3.5">
                                <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-[#16263D] mb-1.5">
                                  <ListChecks className="w-3.5 h-3.5 text-[#0D9488]" />
                                  <span>Operational Assumptions</span>
                                </div>
                                <ul className="space-y-1 text-xs text-[#4C627D]">
                                  {(Array.isArray(opt.operational_assumptions)
                                    ? opt.operational_assumptions
                                    : []
                                  ).map((a, i) => (
                                    <li key={i} className="flex gap-2">
                                      <span>•</span>
                                      <span>{a}</span>
                                    </li>
                                  ))}
                                </ul>
                              </div>

                              <div className="rounded-xl bg-[#FFF1F2] border border-[#FECDD3] p-3.5">
                                <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-[#9F1239] mb-1.5">
                                  <AlertTriangle className="w-3.5 h-3.5" />
                                  <span>Potential Risks</span>
                                </div>
                                <ul className="space-y-1 text-xs text-[#881337]">
                                  {(Array.isArray(opt.potential_risks)
                                    ? opt.potential_risks
                                    : []
                                  ).map((risk, i) => (
                                    <li key={i} className="flex gap-2">
                                      <span>•</span>
                                      <span>{risk}</span>
                                    </li>
                                  ))}
                                </ul>
                              </div>

                              {opt.is_illustrative_estimate && (
                                <p className="text-[11px] text-[#5A718E] bg-[#F4F8FF] border border-[#D5E3F5] rounded-lg px-3 py-2">
                                  <strong>Illustrative Estimate:</strong>{' '}
                                  {opt.estimate_disclaimer}
                                </p>
                              )}

                              <button
                                type="button"
                                disabled={latestSavedDecision !== null}
                                onClick={() => onSelectOption(opt.option_code)}
                                className={`mt-auto w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl border text-xs sm:text-sm font-semibold transition-colors cursor-pointer disabled:opacity-60 disabled:cursor-not-allowed ${themeClasses.btn}`}
                              >
                                {isSelected && <Check className="w-4 h-4" />}
                                <span>
                                  {isSelected
                                    ? 'Selected Response Plan'
                                    : 'Select Plan'}
                                </span>
                              </button>
                            </div>
                          </article>
                        );
                      })}
                    </div>

                    <div className="bg-white rounded-2xl border border-[#D5E3F5] px-5 py-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                      <div className="text-sm text-[#4C627D]">
                        Selected plan:{' '}
                        <strong className="text-[#16263D] font-semibold">
                          {activeOptionObj?.title ??
                            formatOptionLabel(effectiveOptionCode)}
                        </strong>
                      </div>
                      <button
                        type="button"
                        onClick={() => setActiveTab('decision-history')}
                        className="inline-flex items-center justify-center gap-2 px-5 py-2.5 rounded-xl bg-[#2563EB] hover:bg-[#1D4ED8] text-xs sm:text-sm font-semibold text-white transition-colors cursor-pointer whitespace-nowrap"
                      >
                        <span>Proceed to Human Approval &amp; History</span>
                        <ArrowRight className="w-4 h-4" />
                      </button>
                    </div>
                  </motion.div>
                )}

                {/* TAB 7: DECISION HISTORY */}
                {activeTab === 'decision-history' && (
                  <motion.div
                    key="decision-history"
                    initial={{ opacity: 0, y: 8 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ duration: 0.22 }}
                    role="tabpanel"
                    id="portal-panel-decision-history"
                    aria-labelledby="portal-tab-decision-history"
                    className="space-y-6"
                  >
                    <div className="bg-white rounded-2xl border border-[#D5E3F5] p-5 sm:p-6">
                      <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-[#4F46E5] mb-1">
                        <UserCheck className="w-4 h-4" />
                        <span>Human Verification &amp; Sign-Off</span>
                      </div>
                      <h3 className="font-display text-lg font-bold text-[#16263D]">
                        Approve &amp; Persist Operational Decision
                      </h3>

                      {latestSavedDecision ? (
                        <div className="mt-5 rounded-2xl border-2 border-[#0D9488] bg-[#ECFDF5] p-5 space-y-4">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="flex items-center gap-2 text-[#0F766E] font-bold">
                              <CheckCircle2 className="w-5 h-5" />
                              <span>
                                Decision Approved &amp; Persisted for Active Replay
                              </span>
                            </div>
                            <span className="inline-flex items-center gap-1.5 rounded-full bg-white border border-[#0D9488] px-3 py-0.5 text-xs font-bold text-[#0F766E]">
                              <Lock className="w-3.5 h-3.5" />
                              {latestSavedDecision.decision_status}
                            </span>
                          </div>
                          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs bg-white/85 rounded-xl border border-[#A7F3D0] p-4">
                            <div>
                              <div className="text-[#5A718E]">Selected Action</div>
                              <div className="font-bold text-[#16263D] mt-0.5">
                                {formatOptionLabel(latestSavedDecision.selected_option)}
                              </div>
                            </div>
                            <div>
                              <div className="text-[#5A718E]">Reviewer Identity</div>
                              <div className="font-bold text-[#16263D] mt-0.5">
                                {latestSavedDecision.approved_by}
                              </div>
                            </div>
                            <div>
                              <div className="text-[#5A718E]">
                                Server Timestamp (IST)
                              </div>
                              <div className="font-mono font-bold text-[#16263D] mt-0.5">
                                {formatISTDateTime(latestSavedDecision.approved_at)}
                              </div>
                            </div>
                            <div>
                              <div className="text-[#5A718E]">Decision ID</div>
                              <div className="font-mono font-bold text-[#16263D] mt-0.5">
                                {latestSavedDecision.decision_id}
                              </div>
                            </div>
                          </div>
                          {latestSavedDecision.notes && (
                            <p className="text-xs text-[#16263D] bg-white/75 rounded-lg border border-[#A7F3D0] px-3 py-2">
                              <strong>Operational Notes:</strong>{' '}
                              {latestSavedDecision.notes}
                            </p>
                          )}
                          <p className="text-xs text-[#0F766E]">
                            Note: Human approval records an operational dispatch
                            decision only and does not certify vaccine safety or
                            viability. Click &ldquo;Replay Fog Scenario&rdquo; to start a
                            new replay cycle.
                          </p>
                        </div>
                      ) : (
                        <form
                          onSubmit={handleSaveDecision}
                          className="grid grid-cols-1 lg:grid-cols-12 gap-5 mt-5"
                          noValidate
                        >
                          <div className="lg:col-span-5 rounded-xl bg-[#F4F8FF] border border-[#D5E3F5] p-4 flex flex-col justify-between gap-4">
                            <div className="space-y-3 text-sm">
                              <div className="flex justify-between">
                                <span className="text-[#5A718E]">Shipment</span>
                                <span className="font-mono font-semibold text-[#16263D]">
                                  {shipment.shipment_id}
                                </span>
                              </div>
                              <div className="flex justify-between">
                                <span className="text-[#5A718E]">Active Replay</span>
                                <span className="font-mono text-xs font-semibold text-[#16263D]">
                                  {shipment.active_replay_id}
                                </span>
                              </div>
                              <div className="flex justify-between gap-4">
                                <span className="text-[#5A718E]">Response Plan</span>
                                <span className="font-semibold text-right text-[#16263D]">
                                  {activeOptionObj?.title ??
                                    formatOptionLabel(effectiveOptionCode)}
                                </span>
                              </div>
                              <div className="flex justify-between">
                                <span className="text-[#5A718E]">Last Payload</span>
                                <span className="font-mono font-semibold text-[#2563EB]">
                                  {currentTemp !== null
                                    ? `${currentTemp.toFixed(1)}°C`
                                    : '—'}
                                </span>
                              </div>
                              <div className="flex justify-between gap-2">
                                <span className="text-[#5A718E]">Risk Evidence</span>
                                <span className="font-semibold text-right text-[#16263D]">
                                  {riskAssessment?.risk_state ?? 'Pending'}
                                </span>
                              </div>
                            </div>

                            <div className="rounded-xl bg-[#FFFBEB] border border-[#FCD34D] p-3.5 text-xs text-[#78350F] leading-relaxed flex items-start gap-2.5">
                              <AlertTriangle className="w-4 h-4 text-[#B45309] shrink-0 mt-0.5" />
                              <span>
                                Human verification is required before persisting an
                                operational decision. Approval does not certify vaccine
                                safety or administration.
                              </span>
                            </div>
                          </div>

                          <div className="lg:col-span-7 space-y-4">
                            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                              <div>
                                <label
                                  htmlFor="portal-response-select"
                                  className="block text-xs font-semibold text-[#16263D] mb-1.5"
                                >
                                  Selected Response
                                </label>
                                <select
                                  id="portal-response-select"
                                  value={effectiveOptionCode}
                                  onChange={(e) =>
                                    onSelectOption(
                                      e.target.value as ResponseOptionCode
                                    )
                                  }
                                  className="w-full rounded-xl border border-[#D5E3F5] bg-[#F4F8FF] px-3 py-2 text-sm text-[#16263D] focus:outline-none focus:ring-2 focus:ring-[#2563EB]"
                                >
                                  {safeResponseOptions.map((opt) => (
                                    <option
                                      key={opt.option_code}
                                      value={opt.option_code}
                                    >
                                      {opt.title}
                                    </option>
                                  ))}
                                </select>
                              </div>

                              <div>
                                <label
                                  htmlFor="portal-approver-input"
                                  className="block text-xs font-semibold text-[#16263D] mb-1.5"
                                >
                                  Reviewer Name / Staff ID{' '}
                                  <span className="text-[#E11D48]">*</span>
                                </label>
                                <input
                                  id="portal-approver-input"
                                  type="text"
                                  required
                                  minLength={2}
                                  value={approverName}
                                  onChange={(e) => {
                                    setApproverName(e.target.value);
                                    if (approvalError) setApprovalError(null);
                                  }}
                                  placeholder="e.g., ANM Priya Sharma (PHC Rampur)"
                                  className="w-full rounded-xl border border-[#D5E3F5] bg-white px-3 py-2 text-sm text-[#16263D] placeholder:text-[#8499B3] focus:outline-none focus:ring-2 focus:ring-[#2563EB]"
                                />
                              </div>
                            </div>

                            <div>
                              <label
                                htmlFor="portal-notes-input"
                                className="block text-xs font-semibold text-[#16263D] mb-1.5"
                              >
                                Reviewer Notes (Optional)
                              </label>
                              <textarea
                                id="portal-notes-input"
                                rows={2}
                                value={operationalNotes}
                                onChange={(e) => setOperationalNotes(e.target.value)}
                                placeholder="Enter driver call summary, cold-box dispatch confirmation, or quarantine instructions..."
                                className="w-full rounded-xl border border-[#D5E3F5] bg-white px-3 py-2 text-sm text-[#16263D] placeholder:text-[#8499B3] focus:outline-none focus:ring-2 focus:ring-[#2563EB]"
                              />
                            </div>

                            <label className="flex items-start gap-2.5 text-xs text-[#16263D] cursor-pointer">
                              <input
                                type="checkbox"
                                checked={confirmed}
                                onChange={(e) => {
                                  setConfirmed(e.target.checked);
                                  if (approvalError) setApprovalError(null);
                                }}
                                className="mt-0.5 w-4 h-4 rounded border-[#CFE0F5] accent-[#2563EB] cursor-pointer"
                              />
                              <span>
                                I confirm human review of telemetry evidence and
                                limitations. This action records an operational step only
                                and does not certify vaccine potency.
                              </span>
                            </label>

                            {approvalError && (
                              <div
                                role="alert"
                                className="rounded-lg bg-[#FFF1F2] border border-[#FECDD3] px-3 py-2 text-xs font-medium text-[#9F1239]"
                              >
                                {approvalError}
                              </div>
                            )}

                            <div className="flex justify-end">
                              <button
                                type="submit"
                                disabled={submittingDecision}
                                className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-[#2563EB] hover:bg-[#1D4ED8] disabled:opacity-60 text-xs sm:text-sm font-semibold text-white transition-colors cursor-pointer"
                              >
                                <ShieldCheck className="w-4 h-4" />
                                <span>
                                  {submittingDecision
                                    ? 'Persisting Decision...'
                                    : 'Confirm & Save Decision'}
                                </span>
                              </button>
                            </div>
                          </div>
                        </form>
                      )}
                    </div>

                    {/* Backend Persisted Audit History Table */}
                    <div className="bg-white rounded-2xl border border-[#D5E3F5] p-5 sm:p-6">
                      <div className="flex items-center justify-between gap-3 pb-4 border-b border-[#EDF4FF]">
                        <div>
                          <h3 className="font-display text-lg font-bold text-[#16263D]">
                            Persisted Decision History
                          </h3>
                          <p className="text-xs sm:text-sm text-[#5A718E]">
                            Audit log persisted in backend database (DynamoDB / SQLite)
                            across refreshes &amp; replays
                          </p>
                        </div>
                        <span className="font-mono text-xs font-bold px-3 py-1 rounded-full bg-[#EDF4FF] border border-[#D5E3F5] text-[#2563EB]">
                          {safeDecisions.length} record(s)
                        </span>
                      </div>

                      {safeDecisions.length === 0 ? (
                        <div className="py-10 text-center flex flex-col items-center">
                          <div className="w-11 h-11 rounded-2xl bg-[#EFF6FF] border border-[#BFDBFE] flex items-center justify-center text-[#2563EB] mb-3">
                            <FileClock className="w-5 h-5" />
                          </div>
                          <p className="font-display text-sm font-bold text-[#16263D]">
                            No approval records logged yet
                          </p>
                          <p className="text-xs text-[#5A718E] max-w-md mt-1 leading-relaxed">
                            Submit a confirmed decision in the sign-off panel above to
                            generate an auditable record with reviewer identity,
                            server-side timestamp, risk snapshot, and notes.
                          </p>
                        </div>
                      ) : (
                        <div className="mt-4 overflow-x-auto">
                          <table className="w-full min-w-[720px] text-left border-collapse">
                            <thead>
                              <tr className="border-b border-[#D5E3F5] text-[11px] font-semibold uppercase tracking-wider text-[#5A718E]">
                                <th className="py-2.5 pr-4">Shipment / Replay</th>
                                <th className="py-2.5 px-4">Selected Response</th>
                                <th className="py-2.5 px-4">Reviewer</th>
                                <th className="py-2.5 px-4">Timestamp (IST)</th>
                                <th className="py-2.5 px-4">Risk Snapshot</th>
                                <th className="py-2.5 pl-4">Reviewer Notes</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-[#EDF4FF] text-sm">
                              {safeDecisions.map((d) => {
                                const riskSnap =
                                  typeof d.risk_snapshot?.risk_state === 'string'
                                    ? d.risk_snapshot.risk_state
                                    : 'Recorded';
                                return (
                                  <tr key={d.decision_id} className="align-top">
                                    <td className="py-3 pr-4 whitespace-nowrap">
                                      <div className="font-mono font-semibold text-[#2563EB]">
                                        {d.shipment_id}
                                      </div>
                                      <div className="font-mono text-[10px] text-[#5A718E]">
                                        {d.replay_id}
                                      </div>
                                    </td>
                                    <td className="py-3 px-4 font-medium text-[#16263D]">
                                      <div>{formatOptionLabel(d.selected_option)}</div>
                                      <div className="font-mono text-[10px] text-[#5A718E]">
                                        {d.decision_id} · {d.decision_status}
                                      </div>
                                    </td>
                                    <td className="py-3 px-4 text-[#16263D]">
                                      {d.approved_by}
                                    </td>
                                    <td className="py-3 px-4 font-mono tabular-nums text-xs text-[#5A718E] whitespace-nowrap">
                                      {formatISTDateTime(d.approved_at)}
                                    </td>
                                    <td className="py-3 px-4 text-xs text-[#16263D]">
                                      {riskSnap}
                                    </td>
                                    <td className="py-3 pl-4 text-xs sm:text-sm text-[#4C627D] max-w-xs">
                                      {d.notes ?? '—'}
                                    </td>
                                  </tr>
                                );
                              })}
                            </tbody>
                          </table>
                        </div>
                      )}
                    </div>
                  </motion.div>
                )}
              </>
            )}
          </div>
        </div>
      </div>
    </section>
  );
};
