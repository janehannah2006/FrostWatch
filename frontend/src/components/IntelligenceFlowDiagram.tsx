import React, { useEffect, useRef, useState } from 'react';
import { motion } from 'motion/react';
import {
  Cpu,
  Database,
  ShieldAlert,
  Sparkles,
  UserCheck,
  ArrowRight,
  ArrowDown,
  Play,
  RotateCcw,
  CheckCircle2,
  AlertTriangle,
  AlertOctagon,
} from 'lucide-react';
import { PortalTabId } from './OperationalDashboard';
import { extractApiErrorMessage, frostwatchApi } from '../services/apiClient';
import { RiskAssessment, RiskState, Shipment } from '../types/frostwatch';

interface IntelligenceFlowDiagramProps {
  onOpenDashboard: (tab?: PortalTabId) => void;
  shipment?: Shipment | null;
}

interface ArchBlock {
  step: number;
  id: string;
  title: string;
  tech: string;
  summary: string;
  icon: React.ComponentType<{ className?: string }>;
  pastelBg: string;
  pastelBorder: string;
  activeShadow: string;
  badgeColor: string;
}

const ARCH_BLOCKS: ArchBlock[] = [
  {
    step: 1,
    id: 'sensor',
    title: 'SIMULATED INPUT',
    tech: 'Simulation Stream',
    summary: 'Generates simulated payload temperature.',
    icon: Cpu,
    pastelBg: 'bg-[#EFF6FF]',
    pastelBorder: 'border-[#93C5FD]',
    activeShadow: 'shadow-[4px_4px_0px_#2563EB]',
    badgeColor: 'text-[#1D4ED8]',
  },
  {
    step: 2,
    id: 'pipeline',
    title: 'DATA PIPELINE',
    tech: 'FastAPI + Database',
    summary: 'Collects and stores readings.',
    icon: Database,
    pastelBg: 'bg-[#ECFDF5]',
    pastelBorder: 'border-[#6EE7B7]',
    activeShadow: 'shadow-[4px_4px_0px_#0D9488]',
    badgeColor: 'text-[#0F766E]',
  },
  {
    step: 3,
    id: 'risk-engine',
    title: 'RISK ENGINE',
    tech: 'Python Rule-Based Evaluation',
    summary: 'Checks configured temperature boundaries and monitoring evidence.',
    icon: ShieldAlert,
    pastelBg: 'bg-[#FFFBEB]',
    pastelBorder: 'border-[#FCD34D]',
    activeShadow: 'shadow-[4px_4px_0px_#D97706]',
    badgeColor: 'text-[#B45309]',
  },
  {
    step: 4,
    id: 'ai-agent',
    title: 'STRANDS AI AGENT',
    tech: 'Groq API (openai/gpt-oss-20b)',
    summary: 'Interprets evidence and explains operational options.',
    icon: Sparkles,
    pastelBg: 'bg-[#F3E8FF]',
    pastelBorder: 'border-[#D8B4FE]',
    activeShadow: 'shadow-[4px_4px_0px_#7C3AED]',
    badgeColor: 'text-[#6D28D9]',
  },
  {
    step: 5,
    id: 'human-approval',
    title: 'HUMAN APPROVAL',
    tech: 'Health Worker',
    summary: 'Reviews and confirms an operational decision.',
    icon: UserCheck,
    pastelBg: 'bg-[#F0FDFA]',
    pastelBorder: 'border-[#5EEAD4]',
    activeShadow: 'shadow-[4px_4px_0px_#0D9488]',
    badgeColor: 'text-[#0F766E]',
  },
];

function getToneFromRiskState(state: RiskState): 'teal' | 'amber' | 'rose' {
  if (state === 'Within configured range') return 'teal';
  if (
    state === 'Lower boundary excursion' ||
    state === 'Upper boundary excursion'
  ) {
    return 'rose';
  }
  return 'amber';
}

export const IntelligenceFlowDiagram: React.FC<IntelligenceFlowDiagramProps> = ({
  onOpenDashboard,
  shipment,
}) => {
  const minTemp = shipment?.min_temp ?? 2.0;
  const maxTemp = shipment?.max_temp ?? 8.0;
  const shipmentId = shipment?.shipment_id ?? 'FW-001';

  const [tempInput, setTempInput] = useState<string>('2.0');
  const [activeStage, setActiveStage] = useState<number | null>(null);
  const [isAnimating, setIsAnimating] = useState(false);
  const [assessment, setAssessment] = useState<RiskAssessment | null>(null);
  const [readingSource, setReadingSource] = useState<string>('SIMULATED_FLOW_DIAGRAM');
  const [inputError, setInputError] = useState<string | null>(null);
  const timersRef = useRef<number[]>([]);

  const clearScheduledTimers = () => {
    timersRef.current.forEach((id) => window.clearTimeout(id));
    timersRef.current = [];
  };

  useEffect(() => {
    return () => clearScheduledTimers();
  }, []);

  const handleSimulate = async (e: React.FormEvent) => {
    e.preventDefault();
    const parsed = Number.parseFloat(tempInput);
    if (Number.isNaN(parsed) || parsed < -40 || parsed > 60) {
      setInputError('Enter a valid payload temperature between -40°C and 60°C.');
      return;
    }

    setInputError(null);
    clearScheduledTimers();
    setIsAnimating(true);
    setActiveStage(1);
    setAssessment(null);

    const roundedTemp = Math.round(parsed * 10) / 10;

    try {
      const t2 = window.setTimeout(() => setActiveStage(2), 260);
      timersRef.current = [t2];

      const simRes = await frostwatchApi.simulateRisk({
        temp_c: roundedTemp,
        min_temp_c: minTemp,
        max_temp_c: maxTemp,
        shipment_id: shipmentId,
      });

      setReadingSource(simRes.reading_source);

      const t3 = window.setTimeout(() => {
        setActiveStage(3);
        setAssessment(simRes.assessment);
      }, 450);
      const t4 = window.setTimeout(() => setActiveStage(4), 1050);
      const t5 = window.setTimeout(() => {
        setActiveStage(5);
        setIsAnimating(false);
      }, 1500);

      timersRef.current = [t2, t3, t4, t5];
    } catch (err) {
      clearScheduledTimers();
      setIsAnimating(false);
      setActiveStage(null);
      setInputError(
        `Backend risk simulation failed: ${extractApiErrorMessage(err)}`
      );
    }
  };

  const handleReset = () => {
    clearScheduledTimers();
    setTempInput('2.0');
    setActiveStage(null);
    setIsAnimating(false);
    setAssessment(null);
    setInputError(null);
  };

  const activeBlock =
    activeStage !== null
      ? ARCH_BLOCKS.find((b) => b.step === activeStage) ?? null
      : null;

  const tone = assessment ? getToneFromRiskState(assessment.risk_state) : 'amber';

  return (
    <div className="max-w-[1280px] mx-auto px-4 sm:px-6 lg:px-8">
      <motion.div
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.3, ease: [0.16, 1, 0.3, 1] }}
        className="bg-white rounded-2xl border-2 border-[#16263D] shadow-[6px_6px_0px_#2563EB] p-5 sm:p-7 space-y-6"
      >
        {/* 1. Section Heading + Active Stage Indicator */}
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4 pb-4 border-b border-[#D5E3F5]">
          <div>
            <span className="font-mono text-[11px] font-extrabold uppercase tracking-wider text-[#2563EB]">
              System Flow Diagram
            </span>
            <h2 className="font-display text-2xl sm:text-3xl font-black tracking-tight text-[#16263D] mt-0.5">
              Inside the Frostwatch Intelligence
            </h2>
            <p className="text-sm text-[#4C627D] mt-1">
              See how temperature data flows through FastAPI and the Python
              deterministic risk engine into an informed operational decision.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2.5 self-start lg:self-center">
            <div className="px-3.5 py-2 rounded-lg bg-[#F4F8FF] border-2 border-[#16263D] text-xs font-mono font-bold text-[#16263D] flex items-center gap-2">
              <span className="text-[#5A718E]">Active Stage:</span>
              <span className="text-[#2563EB]">
                {activeBlock
                  ? `${activeBlock.step}/5 · ${activeBlock.title}`
                  : 'Ready · Click Simulate'}
              </span>
            </div>
          </div>
        </div>

        {/* 2. Compact 5-Block Architecture Diagram */}
        <div className="grid grid-cols-1 lg:grid-cols-[1fr_auto_1fr_auto_1fr_auto_1fr_auto_1fr] gap-2.5 lg:gap-2 items-stretch">
          {ARCH_BLOCKS.map((block, idx) => {
            const Icon = block.icon;
            const isActive = activeStage === block.step;
            const isPassed = activeStage !== null && activeStage > block.step;
            const isRiskHighlighted =
              block.id === 'risk-engine' &&
              activeStage !== null &&
              activeStage >= 3;
            const hasNext = idx < ARCH_BLOCKS.length - 1;

            return (
              <React.Fragment key={block.id}>
                <motion.div
                  animate={{
                    scale: isActive ? 1.02 : 1,
                    y: isActive ? -2 : 0,
                  }}
                  transition={{ duration: 0.22 }}
                  className={`rounded-xl p-3.5 border-2 transition-all flex flex-col justify-between gap-2.5 ${
                    block.pastelBg
                  } ${
                    isActive || isRiskHighlighted
                      ? `border-[#16263D] ${block.activeShadow}`
                      : isPassed
                        ? 'border-[#16263D]/70 opacity-95'
                        : `${block.pastelBorder} opacity-95`
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <span
                      className={`font-mono text-[10px] font-extrabold uppercase tracking-wider ${block.badgeColor}`}
                    >
                      0{block.step}. {block.title}
                    </span>
                    <span className="w-7 h-7 rounded-lg bg-white border border-[#16263D]/30 flex items-center justify-center shrink-0 text-[#16263D]">
                      <Icon className="w-3.5 h-3.5" />
                    </span>
                  </div>

                  <div>
                    <div className="font-display text-xs font-extrabold text-[#16263D]">
                      {block.tech}
                    </div>
                    <p className="text-[11px] text-[#354C6B] leading-snug mt-1">
                      {block.summary}
                    </p>
                  </div>
                </motion.div>

                {hasNext && (
                  <>
                    <div
                      aria-hidden="true"
                      className="hidden lg:flex items-center justify-center px-0.5"
                    >
                      <motion.div
                        animate={{
                          x:
                            activeStage !== null && activeStage === block.step
                              ? [0, 3, 0]
                              : 0,
                          opacity:
                            activeStage !== null && activeStage >= block.step
                              ? 1
                              : 0.55,
                        }}
                        transition={{
                          duration: 0.45,
                          repeat:
                            activeStage !== null && activeStage === block.step
                              ? Infinity
                              : 0,
                        }}
                        className={
                          activeStage !== null && activeStage >= block.step
                            ? 'text-[#2563EB]'
                            : 'text-[#64748B]'
                        }
                      >
                        <ArrowRight className="w-4 h-4" />
                      </motion.div>
                    </div>

                    <div
                      aria-hidden="true"
                      className="flex lg:hidden items-center justify-center py-0.5"
                    >
                      <ArrowDown
                        className={`w-4 h-4 ${
                          activeStage !== null && activeStage >= block.step
                            ? 'text-[#2563EB]'
                            : 'text-[#64748B]'
                        }`}
                      />
                    </div>
                  </>
                )}
              </React.Fragment>
            );
          })}
        </div>

        {/* 3. Compact Interactive Backend-Connected Simulation Panel */}
        <div className="rounded-xl bg-[#F4F8FF] border-2 border-[#16263D] p-4 sm:p-5">
          <div className="flex flex-col xl:flex-row xl:items-center justify-between gap-4">
            <div className="space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="font-display text-sm sm:text-base font-extrabold text-[#16263D]">
                  Try a Quick Simulation
                </h3>
                <span className="inline-flex items-center px-2 py-0.5 rounded bg-[#CCFBF1] border border-[#0D9488] font-mono text-[10px] font-extrabold uppercase text-[#0F766E]">
                  SIMULATED · Python Risk Engine API
                </span>
              </div>
              <p className="text-xs text-[#4C627D]">
                Configured Minimum:{' '}
                <strong className="font-mono text-[#16263D]">
                  {minTemp.toFixed(1)}°C
                </strong>{' '}
                · Configured Maximum:{' '}
                <strong className="font-mono text-[#16263D]">
                  {maxTemp.toFixed(1)}°C
                </strong>{' '}
                · Submits directly to{' '}
                <code className="font-mono text-[#2563EB]">
                  POST /api/v1/scenario/simulate-risk
                </code>
                .
              </p>
            </div>

            <form
              onSubmit={handleSimulate}
              className="flex flex-wrap items-center gap-2.5"
              noValidate
            >
              <label
                htmlFor="quick-sim-temp"
                className="text-xs font-bold text-[#16263D] whitespace-nowrap"
              >
                Payload (°C):
              </label>
              <input
                id="quick-sim-temp"
                type="number"
                step="0.1"
                value={tempInput}
                onChange={(e) => {
                  setTempInput(e.target.value);
                  if (inputError) setInputError(null);
                }}
                className="w-24 px-3 py-1.5 rounded-lg bg-white border-2 border-[#16263D] font-mono tabular-nums text-sm font-bold text-[#16263D] focus:outline-none focus:ring-2 focus:ring-[#2563EB]"
              />

              <button
                type="submit"
                disabled={isAnimating}
                className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg bg-[#2563EB] hover:bg-[#1D4ED8] disabled:opacity-70 text-xs font-extrabold uppercase tracking-wide text-white border-2 border-[#16263D] shadow-[2px_2px_0px_#16263D] transition-all cursor-pointer whitespace-nowrap"
              >
                <Play className="w-3.5 h-3.5" />
                <span>{isAnimating ? 'Evaluating...' : 'Simulate'}</span>
              </button>

              <button
                type="button"
                onClick={handleReset}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-white hover:bg-[#E8F1FE] text-xs font-bold text-[#16263D] border-2 border-[#16263D] transition-colors cursor-pointer whitespace-nowrap"
              >
                <RotateCcw className="w-3.5 h-3.5" />
                <span>Reset</span>
              </button>
            </form>
          </div>

          {inputError && (
            <div
              role="alert"
              className="mt-3 rounded-lg bg-[#FFF1F2] border border-[#FECDD3] px-3 py-2 text-xs font-semibold text-[#9F1239]"
            >
              {inputError}
            </div>
          )}

          {assessment && (
            <motion.div
              initial={{ opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.2 }}
              className={`mt-4 rounded-xl border-2 p-3.5 sm:p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 ${
                tone === 'teal'
                  ? 'bg-[#ECFDF5] border-[#0D9488]'
                  : tone === 'amber'
                    ? 'bg-[#FFFBEB] border-[#D97706]'
                    : 'bg-[#FFF1F2] border-[#E11D48]'
              }`}
            >
              <div className="flex items-start gap-3">
                <span className="mt-0.5 shrink-0">
                  {tone === 'teal' ? (
                    <CheckCircle2 className="w-5 h-5 text-[#0F766E]" />
                  ) : tone === 'amber' ? (
                    <AlertTriangle className="w-5 h-5 text-[#B45309]" />
                  ) : (
                    <AlertOctagon className="w-5 h-5 text-[#BE123C]" />
                  )}
                </span>
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className={`text-xs font-extrabold uppercase tracking-wide ${
                        tone === 'teal'
                          ? 'text-[#0F766E]'
                          : tone === 'amber'
                            ? 'text-[#92400E]'
                            : 'text-[#9F1239]'
                      }`}
                    >
                      {assessment.risk_state}
                    </span>
                    <span className="font-mono tabular-nums text-xs font-bold text-[#16263D]">
                      · Input: {assessment.current_temp_c?.toFixed(1)}°C
                    </span>
                    <span className="font-mono text-[10px] font-bold px-2 py-0.5 rounded bg-white border border-[#16263D]/30 text-[#16263D]">
                      SOURCE: {readingSource}
                    </span>
                  </div>
                  <p className="text-xs sm:text-sm text-[#16263D] leading-relaxed">
                    {(Array.isArray(assessment.available_evidence)
                      ? assessment.available_evidence
                      : []
                    )
                      .slice(2)
                      .join(' ') ||
                      (Array.isArray(assessment.available_evidence)
                        ? assessment.available_evidence.join(' ')
                        : '')}
                  </p>
                  {activeStage !== null && activeStage >= 4 && (
                    <p className="text-[11px] text-[#4C627D]">
                      Simulation only (not persisted to shipment telemetry). Flow
                      continues to Strands AI Agent + Groq API (when
                      configured) and Health Worker verification—no automated
                      medical sign-off occurs.
                    </p>
                  )}
                </div>
              </div>

              <button
                type="button"
                onClick={() => onOpenDashboard('monitoring')}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-white border-2 border-[#16263D] text-xs font-bold text-[#16263D] hover:bg-[#F4F8FF] whitespace-nowrap shrink-0 cursor-pointer self-start sm:self-center"
              >
                <span>Open Live Data</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
            </motion.div>
          )}
        </div>
      </motion.div>
    </div>
  );
};
