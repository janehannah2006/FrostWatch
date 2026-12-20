import React from 'react';
import { motion } from 'motion/react';
import {
  Thermometer,
  Scale,
  ClipboardCheck,
  Radio,
  ShieldAlert,
  Sparkles,
  UserCheck,
  ArrowRight,
  ArrowDown,
} from 'lucide-react';
import { PortalTabId } from './OperationalDashboard';
import { IntelligenceFlowDiagram } from './IntelligenceFlowDiagram';
import { Reading, RiskAssessment, Shipment } from '../types/frostwatch';

interface AboutAndWorkflowSectionProps {
  onOpenDashboard: (tab?: PortalTabId) => void;
  shipment: Shipment | null;
  readings: Reading[];
  latestReading: Reading | null;
  riskAssessment: RiskAssessment | null;
}

const ABOUT_CARDS = [
  {
    number: '01',
    title: 'Monitor',
    description:
      'Track payload temperature, ambient winter air conditions, and transit delay status.',
    detail: '9-interval thermal visibility with winter fog delay tracking.',
    icon: Thermometer,
    surface: 'bg-[#EFF6FF] border-[#16263D]',
    iconWrap: 'bg-white border-[#16263D] text-[#2563EB]',
    numColor: 'text-[#1D4ED8]',
    shadow: 'shadow-[5px_5px_0px_#2563EB]',
    targetTab: 'monitoring' as PortalTabId,
  },
  {
    number: '02',
    title: 'Understand',
    description:
      'Evaluate temperature boundaries, cooling trends, reading freshness, and missing evidence.',
    detail: 'Deterministic rules distinguish known facts from unverified gaps.',
    icon: Scale,
    surface: 'bg-[#ECFDF5] border-[#16263D]',
    iconWrap: 'bg-white border-[#16263D] text-[#0D9488]',
    numColor: 'text-[#0F766E]',
    shadow: 'shadow-[5px_5px_0px_#0D9488]',
    targetTab: 'ai-insights' as PortalTabId,
  },
  {
    number: '03',
    title: 'Respond',
    description:
      'Compare operational response options and record human-approved decisions.',
    detail: 'Structured side-by-side actions with persistent audit sign-off.',
    icon: ClipboardCheck,
    surface: 'bg-[#EEF2FF] border-[#16263D]',
    iconWrap: 'bg-white border-[#16263D] text-[#4F46E5]',
    numColor: 'text-[#4338CA]',
    shadow: 'shadow-[5px_5px_0px_#4F46E5]',
    targetTab: 'decision-history' as PortalTabId,
  },
];

export const AboutAndWorkflowSection: React.FC<AboutAndWorkflowSectionProps> = ({
  onOpenDashboard,
  shipment,
  readings,
  latestReading,
  riskAssessment,
}) => {
  const safeReadings = Array.isArray(readings) ? readings : [];
  const firstTemp =
    safeReadings.length > 0 && typeof safeReadings[0]?.temp_c === 'number'
      ? `${safeReadings[0].temp_c.toFixed(1)}°C`
      : '5.2°C';
  const lastTemp =
    latestReading && typeof latestReading.temp_c === 'number'
      ? `${latestReading.temp_c.toFixed(1)}°C`
      : '2.0°C';
  const ambientTemp =
    latestReading && typeof latestReading.ambient_c === 'number'
      ? `${latestReading.ambient_c.toFixed(1)}°C`
      : '-3.0°C';
  const minTemp =
    shipment && typeof shipment.min_temp === 'number'
      ? shipment.min_temp.toFixed(1)
      : '2.0';
  const maxTemp =
    shipment && typeof shipment.max_temp === 'number'
      ? shipment.max_temp.toFixed(1)
      : '8.0';
  const marginText =
    riskAssessment && typeof riskAssessment.distance_to_min_c === 'number'
      ? `${riskAssessment.distance_to_min_c.toFixed(1)}°C`
      : '0.0°C';
  const riskStateText = riskAssessment?.risk_state ?? 'AT LOWER BOUNDARY';

  const stages = [
    {
      stage: 'STAGE 1 · SENSOR DATA',
      title: 'Telemetry Capture',
      description:
        'Generates and collects explicitly labelled simulated payload and external ambient temperature telemetry streams.',
      icon: Radio,
      tint: 'bg-[#EFF6FF] border-[#16263D]',
      stageColor: 'text-[#2563EB]',
      iconColor: 'text-[#2563EB]',
      shadow: 'shadow-[4px_4px_0px_#2563EB]',
      targetTab: 'monitoring' as PortalTabId,
      preview: (
        <div className="rounded-lg bg-[#F4F8FF] border border-[#16263D]/25 p-3 text-xs space-y-1.5">
          <div className="flex items-center justify-between font-mono tabular-nums">
            <span className="text-[#5A718E]">Payload</span>
            <span className="font-bold text-[#2563EB]">
              {firstTemp} → {lastTemp}
            </span>
          </div>
          <div className="flex items-center justify-between font-mono tabular-nums">
            <span className="text-[#5A718E]">Ambient</span>
            <span className="font-bold text-[#0D9488]">{ambientTemp}</span>
          </div>
        </div>
      ),
    },
    {
      stage: 'STAGE 2 · RISK ENGINE',
      title: 'Deterministic Boundary Check',
      description:
        'Evaluates configured thresholds, cooling slope, packet count, and reading freshness in Python without guessing.',
      icon: ShieldAlert,
      tint: 'bg-[#FFFBEB] border-[#16263D]',
      stageColor: 'text-[#B45309]',
      iconColor: 'text-[#B45309]',
      shadow: 'shadow-[4px_4px_0px_#D97706]',
      targetTab: 'monitoring' as PortalTabId,
      preview: (
        <div className="rounded-lg bg-[#FFFDF5] border border-[#16263D]/25 p-3 text-xs space-y-1.5">
          <div className="flex items-center justify-between">
            <span className="text-[#92400E]">Margin</span>
            <span className="font-mono font-bold text-[#BE123C]">{marginText}</span>
          </div>
          <div className="text-[11px] font-bold text-[#B45309] uppercase">
            {riskStateText}
          </div>
        </div>
      ),
    },
    {
      stage: 'STAGE 3 · AI AGENT',
      title: 'Strands + Groq AI Interface',
      description:
        'Structured Python agent contract powered by Strands Agents and Groq API (openai/gpt-oss-20b) to synthesize evidence and explain operational options.',
      icon: Sparkles,
      tint: 'bg-[#EEF2FF] border-[#16263D]',
      stageColor: 'text-[#4F46E5]',
      iconColor: 'text-[#4F46E5]',
      shadow: 'shadow-[4px_4px_0px_#4F46E5]',
      targetTab: 'ai-insights' as PortalTabId,
      preview: (
        <div className="rounded-lg bg-[#F6F7FF] border border-[#16263D]/25 p-3 text-xs space-y-1.5">
          <div className="font-bold text-[#3730A3]">
            Strands Contract Connected
          </div>
          <div className="text-[11px] text-[#5A718E]">
            Never overrides deterministic risk or potency checks
          </div>
        </div>
      ),
    },
    {
      stage: 'STAGE 4 · HUMAN DECISION',
      title: 'Verified Operational Sign-Off',
      description:
        'A rural health worker reviews response plans, enters field notes, and persists an accountable human-approved decision in DynamoDB / SQLite.',
      icon: UserCheck,
      tint: 'bg-[#ECFDF5] border-[#16263D]',
      stageColor: 'text-[#0F766E]',
      iconColor: 'text-[#0D9488]',
      shadow: 'shadow-[4px_4px_0px_#0D9488]',
      targetTab: 'decision-history' as PortalTabId,
      preview: (
        <div className="rounded-lg bg-[#F2FCF9] border border-[#16263D]/25 p-3 text-xs space-y-1.5">
          <div className="font-bold text-[#0F766E]">
            Approved by Health Worker
          </div>
          <div className="text-[11px] text-[#5A718E]">
            Persisted to backend audit log with IST timestamp
          </div>
        </div>
      ),
    },
  ];

  return (
    <section
      aria-labelledby="about-workflow-heading"
      className="py-10 sm:py-12 space-y-12"
    >
      <IntelligenceFlowDiagram
        onOpenDashboard={onOpenDashboard}
        shipment={shipment}
      />

      <div className="max-w-[1280px] mx-auto px-4 sm:px-6 lg:px-8 space-y-10">
        <motion.div
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.32, ease: [0.16, 1, 0.3, 1] }}
          className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-end"
        >
          <div className="lg:col-span-7 space-y-3">
            <span className="inline-flex items-center px-3 py-1 bg-[#BAE6FD] border-2 border-[#16263D] shadow-[2px_2px_0px_#16263D] font-mono text-[11px] font-extrabold uppercase tracking-wider text-[#16263D]">
              COLD-CHAIN ARCHITECTURE · 02
            </span>
            <h2
              id="about-workflow-heading"
              className="font-display text-3xl sm:text-5xl font-black tracking-tight leading-[1.04] uppercase text-[#16263D] text-balance"
            >
              Make Every Cold-Chain{' '}
              <span className="block text-[#4F46E5]">Decision Clear.</span>
            </h2>
          </div>

          <div className="lg:col-span-5 space-y-4">
            <p className="text-sm sm:text-base text-[#354C6B] leading-relaxed">
              During severe winter conditions, fog and transport delays disrupt
              vaccine deliveries. Frostwatch pairs deterministic thermal checks
              with AI guidance readiness and human-verified clinic sign-off.
            </p>
          </div>
        </motion.div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 items-stretch">
          <div className="bg-white rounded-xl border-2 border-[#16263D] shadow-[6px_6px_0px_#16263D] p-6 sm:p-7 flex flex-col justify-between gap-6">
            <div className="space-y-4">
              <div className="flex items-center justify-between gap-3">
                <span className="font-mono text-xs font-extrabold uppercase tracking-wider text-[#16263D]">
                  01 · TELEMETRY &amp; BOUNDARIES
                </span>
                <span className="font-mono text-xs font-bold text-[#2563EB]">
                  {shipment?.shipment_id ?? 'FW-001'}
                </span>
              </div>
              <p className="text-sm text-[#354C6B] leading-relaxed">
                Inspect {safeReadings.length || 9} interval readings cooling from{' '}
                {firstTemp} down to {lastTemp} as ambient North India fog air
                drops to {ambientTemp}.
              </p>
            </div>

            <div className="pt-4 border-t border-[#D5E3F5] flex flex-wrap items-center justify-between gap-3">
              <div className="px-3.5 py-2 rounded-lg bg-[#F4F8FF] border-2 border-[#16263D] font-mono tabular-nums text-xs font-bold text-[#16263D]">
                Range: {minTemp}–{maxTemp}°C · {marginText} margin
              </div>
              <button
                type="button"
                onClick={() => onOpenDashboard('monitoring')}
                className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg bg-[#BAE6FD] hover:bg-[#7DD3FC] border-2 border-[#16263D] shadow-[3px_3px_0px_#16263D] text-xs font-extrabold uppercase tracking-wide text-[#16263D] transition-all cursor-pointer whitespace-nowrap"
              >
                <span>Open Monitoring</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>

          <div className="bg-[#101B2D] text-white rounded-xl border-2 border-[#16263D] shadow-[6px_6px_0px_#0D9488] p-6 sm:p-7 flex flex-col justify-between gap-6">
            <div className="space-y-4">
              <div className="flex items-center justify-between gap-3">
                <span className="font-mono text-xs font-extrabold uppercase tracking-wider text-[#BAE6FD]">
                  02 · AI &amp; HUMAN SIGN-OFF
                </span>
                <span className="font-mono text-xs font-bold text-[#2DD4BF]">
                  PHC RAMPUR
                </span>
              </div>
              <p className="text-sm text-slate-300 leading-relaxed">
                Check Strands operational risk status, compare three fog-delay
                response plans from FastAPI, and persist a human-approved audit
                record.
              </p>
            </div>

            <div className="pt-4 border-t border-slate-700/80 flex flex-wrap items-center justify-between gap-3">
              <div className="px-3.5 py-2 rounded-lg bg-[#0A1220] border border-slate-600 font-mono text-xs font-semibold text-slate-200">
                3 Plans · Human Confirmation Required
              </div>
              <button
                type="button"
                onClick={() => onOpenDashboard('decision-history')}
                className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg bg-[#0D9488] hover:bg-[#0F766E] border-2 border-white/90 text-xs font-extrabold uppercase tracking-wide text-white transition-all cursor-pointer whitespace-nowrap"
              >
                <span>AI &amp; Approvals</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
          {ABOUT_CARDS.map((card, idx) => {
            const Icon = card.icon;
            return (
              <motion.article
                key={card.number}
                initial={{ opacity: 0, y: 12 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{
                  duration: 0.3,
                  delay: idx * 0.05,
                  ease: [0.16, 1, 0.3, 1],
                }}
                className={`bg-white rounded-xl border-2 border-[#16263D] ${card.shadow} p-6 flex flex-col justify-between gap-5`}
              >
                <div className="space-y-4">
                  <div
                    className={`rounded-lg border-2 p-3.5 flex items-center justify-between ${card.surface}`}
                  >
                    <span
                      className={`font-mono text-sm font-extrabold ${card.numColor}`}
                    >
                      {card.number}. {card.title}
                    </span>
                    <span
                      className={`w-9 h-9 rounded-lg border-2 flex items-center justify-center shrink-0 ${card.iconWrap}`}
                    >
                      <Icon className="w-4 h-4" />
                    </span>
                  </div>

                  <div>
                    <h3 className="font-display text-lg font-extrabold text-[#16263D]">
                      {card.number}. {card.title}
                    </h3>
                    <p className="text-sm text-[#354C6B] leading-relaxed mt-1.5">
                      {card.description}
                    </p>
                  </div>
                </div>

                <div className="pt-4 border-t border-[#D5E3F5] flex items-center justify-between gap-3">
                  <p className="text-xs text-[#5A718E]">{card.detail}</p>
                  <button
                    type="button"
                    onClick={() => onOpenDashboard(card.targetTab)}
                    className="inline-flex items-center gap-1 text-xs font-extrabold uppercase tracking-wide text-[#2563EB] hover:text-[#1D4ED8] whitespace-nowrap shrink-0 cursor-pointer"
                  >
                    <span>Inspect</span>
                    <ArrowRight className="w-3.5 h-3.5" />
                  </button>
                </div>
              </motion.article>
            );
          })}
        </div>
      </div>

      <div className="max-w-[1280px] mx-auto px-4 sm:px-6 lg:px-8">
        <div className="text-center max-w-2xl mx-auto">
          <span className="font-mono text-xs font-bold uppercase tracking-wider text-[#4F46E5]">
            How Frostwatch Works · End-to-End Pipeline
          </span>
          <h3 className="font-display text-2xl sm:text-3xl font-black tracking-tight text-[#16263D] mt-2 text-balance">
            From Shipment Monitoring to Informed Human Action.
          </h3>
          <p className="text-sm sm:text-base text-[#354C6B] mt-2.5 leading-relaxed">
            Four transparent stages connect container sensors to verified clinic
            decisions—keeping deterministic evidence and AI guidance clearly
            separated.
          </p>
        </div>

        <div className="mt-8 grid grid-cols-1 lg:grid-cols-4 gap-5 lg:gap-4 items-stretch relative">
          {stages.map((item, index) => {
            const Icon = item.icon;
            const hasNext = index < stages.length - 1;
            return (
              <div
                key={item.stage}
                className="relative flex flex-col lg:flex-row items-stretch"
              >
                <motion.article
                  initial={{ opacity: 0, y: 12 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{
                    duration: 0.3,
                    delay: index * 0.05,
                    ease: [0.16, 1, 0.3, 1],
                  }}
                  onClick={() => onOpenDashboard(item.targetTab)}
                  className={`flex-1 bg-white rounded-xl border-2 border-[#16263D] ${item.shadow} hover:-translate-y-0.5 transition-all p-5 flex flex-col justify-between gap-4 cursor-pointer`}
                >
                  <div className="space-y-3.5">
                    <div className="flex items-center justify-between gap-2">
                      <span
                        className={`font-mono text-[11px] font-extrabold tracking-wide ${item.stageColor}`}
                      >
                        {item.stage}
                      </span>
                      <span
                        className={`w-8 h-8 rounded-lg border-2 flex items-center justify-center shrink-0 ${item.tint} ${item.iconColor}`}
                      >
                        <Icon className="w-4 h-4" />
                      </span>
                    </div>

                    <div>
                      <h4 className="font-display text-base font-extrabold text-[#16263D]">
                        {item.title}
                      </h4>
                      <p className="text-xs sm:text-sm text-[#354C6B] leading-relaxed mt-1.5">
                        {item.description}
                      </p>
                    </div>
                  </div>

                  {item.preview}
                </motion.article>

                {hasNext && (
                  <div
                    aria-hidden="true"
                    className="hidden lg:flex items-center justify-center px-1.5 shrink-0 text-[#16263D]"
                  >
                    <ArrowRight className="w-4 h-4" />
                  </div>
                )}

                {hasNext && (
                  <div
                    aria-hidden="true"
                    className="flex lg:hidden items-center justify-center py-2 text-[#16263D]"
                  >
                    <ArrowDown className="w-4 h-4" />
                  </div>
                )}
              </div>
            );
          })}
        </div>

        <div className="mt-10 flex justify-center">
          <button
            type="button"
            onClick={() => onOpenDashboard('overview')}
            className="inline-flex items-center gap-2 px-6 py-3 rounded-lg bg-[#2563EB] hover:bg-[#1D4ED8] text-xs sm:text-sm font-extrabold uppercase tracking-wide text-white border-2 border-[#16263D] shadow-[4px_4px_0px_#16263D] hover:translate-x-[1px] hover:translate-y-[1px] hover:shadow-[3px_3px_0px_#16263D] transition-all cursor-pointer"
          >
            <span>Launch Live Operations Portal</span>
            <ArrowRight className="w-4 h-4" />
          </button>
        </div>
      </div>
    </section>
  );
};
