import React, { useState } from 'react';
import { ArrowRight, Pause, Play, Snowflake } from 'lucide-react';
import { PortalTabId } from './OperationalDashboard';
import { Reading, RiskAssessment, Shipment } from '../types/frostwatch';

interface FlowingShowcaseStripProps {
  onOpenDashboard: (tab?: PortalTabId) => void;
  shipment?: Shipment | null;
  latestReading?: Reading | null;
  riskAssessment?: RiskAssessment | null;
}

interface FlowingScene {
  id: string;
  title: string;
  stageTag: string;
  caption: string;
  metric: string;
  imagePath: string;
  targetTab: PortalTabId;
  shadowClass: string;
  accentClass: string;
}

export const FlowingShowcaseStrip: React.FC<FlowingShowcaseStripProps> = ({
  onOpenDashboard,
  shipment,
  latestReading,
  riskAssessment,
}) => {
  const [flowPaused, setFlowPaused] = useState(false);
  const [failedImages, setFailedImages] = useState<Record<string, boolean>>({});

  const markImageFailed = (id: string) => {
    setFailedImages((prev) => ({ ...prev, [id]: true }));
  };

  const payloadMetric = latestReading
    ? `${latestReading.temp_c.toFixed(1)}°C Payload`
    : '2.0–8.0°C Band';
  const delayMetric = shipment ? `${shipment.delay_minutes} Min Delay` : 'Fog Delay';
  const marginMetric =
    riskAssessment && riskAssessment.distance_to_min_c !== null
      ? `${riskAssessment.distance_to_min_c.toFixed(1)}°C Margin`
      : 'Boundary Check';
  const ambientMetric = latestReading
    ? `${latestReading.ambient_c.toFixed(1)}°C Ambient`
    : 'Ambient Monitor';

  const scenes: FlowingScene[] = [
    {
      id: 'sensor-box',
      title: 'Insulated Vaccine Carrier & Probe',
      stageTag: 'Temperature Monitoring',
      caption: 'Continuous thermal telemetry across configured storage boundaries',
      metric: payloadMetric,
      imagePath: '/src/assets/images/coldchain_sensor_box_1797327707237.jpg',
      targetTab: 'monitoring',
      shadowClass: 'shadow-[5px_5px_0px_#2563EB]',
      accentClass: 'text-[#2563EB]',
    },
    {
      id: 'fog-corridor',
      title: 'Winter Fog Transit Corridor',
      stageTag: 'Route Awareness',
      caption: 'Delayed refrigerated van navigating dense North India morning fog',
      metric: delayMetric,
      imagePath: '/src/assets/images/winter_fog_corridor_1797327706286.jpg',
      targetTab: 'overview',
      shadowClass: 'shadow-[5px_5px_0px_#D97706]',
      accentClass: 'text-[#B45309]',
    },
    {
      id: 'ai-analysis',
      title: 'Thermal Corridor & AI Synthesis',
      stageTag: 'AI Decision Support',
      caption: 'Deterministic boundary checks paired with Strands risk interpretation',
      metric: marginMetric,
      imagePath: '/src/assets/images/ai_thermal_analysis_1797327707955.jpg',
      targetTab: 'ai-insights',
      shadowClass: 'shadow-[5px_5px_0px_#4F46E5]',
      accentClass: 'text-[#4F46E5]',
    },
    {
      id: 'phc-signoff',
      title: 'Primary Health Centre Verification',
      stageTag: 'Human-Verified Actions',
      caption: 'Rural health worker reviewing carrier seal and recording audit sign-off',
      metric: 'Verified Log',
      imagePath: '/src/assets/images/health_worker_signoff_1797327707755.jpg',
      targetTab: 'decision-history',
      shadowClass: 'shadow-[5px_5px_0px_#0D9488]',
      accentClass: 'text-[#0F766E]',
    },
    {
      id: 'van-dispatch',
      title: 'Rampur Cold-Chain Dispatch',
      stageTag: 'End-to-End Protection',
      caption: 'Full shipment visibility from regional cold hub to local clinic intake',
      metric: ambientMetric,
      imagePath: '/src/assets/images/frostwatch_hero_illustration_1797325303320.jpg',
      targetTab: 'response-plans',
      shadowClass: 'shadow-[5px_5px_0px_#2563EB]',
      accentClass: 'text-[#2563EB]',
    },
  ];

  return (
    <div className="pt-2 pb-4">
      <div className="max-w-[1280px] mx-auto px-4 sm:px-6 lg:px-8 mb-5 flex flex-col sm:flex-row sm:items-end justify-between gap-4">
        <div>
          <span className="font-mono text-xs font-bold uppercase tracking-wider text-[#2563EB]">
            Cold-Chain Field &amp; Intelligence Stream
          </span>
          <h2 className="font-display text-2xl sm:text-3xl font-black text-[#16263D] mt-1">
            From Refrigerated Transit to Verified Clinic Intake
          </h2>
        </div>
        <button
          type="button"
          onClick={() => setFlowPaused((prev) => !prev)}
          className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg bg-white border-2 border-[#16263D] shadow-[2px_2px_0px_#16263D] text-xs font-bold text-[#16263D] transition-colors cursor-pointer self-start sm:self-auto whitespace-nowrap"
        >
          {flowPaused ? (
            <>
              <Play className="w-3.5 h-3.5 text-[#2563EB]" />
              <span>Resume Flow</span>
            </>
          ) : (
            <>
              <Pause className="w-3.5 h-3.5 text-[#2563EB]" />
              <span>Pause Flow</span>
            </>
          )}
        </button>
      </div>

      <div className="relative overflow-hidden frost-marquee-container py-3">
        <div
          aria-hidden="true"
          className="pointer-events-none hidden sm:block absolute inset-y-0 left-0 w-16 z-10 bg-gradient-to-r from-[#EDF4FF] to-transparent"
        />
        <div
          aria-hidden="true"
          className="pointer-events-none hidden sm:block absolute inset-y-0 right-0 w-16 z-10 bg-gradient-to-l from-[#EDF4FF] to-transparent"
        />

        <div
          className="frost-marquee-track-slow gap-5 px-4"
          style={flowPaused ? { animationPlayState: 'paused' } : undefined}
        >
          {[0, 1].map((dupIndex) => (
            <div
              key={dupIndex}
              className="flex items-stretch gap-5 shrink-0"
              aria-hidden={dupIndex === 1}
            >
              {scenes.map((scene) => {
                const imgKey = `${dupIndex}-${scene.id}`;
                return (
                  <button
                    key={imgKey}
                    type="button"
                    tabIndex={dupIndex === 1 ? -1 : 0}
                    onClick={() => onOpenDashboard(scene.targetTab)}
                    className={`group w-[300px] sm:w-[345px] bg-white rounded-xl border-2 border-[#16263D] ${scene.shadowClass} hover:-translate-y-0.5 transition-all overflow-hidden text-left flex flex-col cursor-pointer shrink-0`}
                  >
                    <div className="bg-[#101B2D] text-white px-3.5 py-2 border-b-2 border-[#16263D] flex items-center justify-between gap-2">
                      <span className="text-[11px] font-mono font-bold uppercase tracking-wider truncate">
                        {scene.stageTag}
                      </span>
                      <span className="font-mono tabular-nums text-[11px] font-bold text-[#BAE6FD] whitespace-nowrap">
                        {scene.metric}
                      </span>
                    </div>

                    <div className="relative w-full aspect-[4/3] overflow-hidden bg-[#E8F1FE]">
                      {!failedImages[scene.id] ? (
                        <img
                          src={scene.imagePath}
                          alt={scene.title}
                          referrerPolicy="no-referrer"
                          onError={() => markImageFailed(scene.id)}
                          className="w-full h-full object-cover group-hover:scale-[1.03] transition-transform duration-500 block"
                        />
                      ) : (
                        <div className="w-full h-full bg-gradient-to-br from-[#EFF6FF] via-white to-[#ECFDF5] flex flex-col items-center justify-center p-5 text-center">
                          <Snowflake className="w-9 h-9 text-[#2563EB] mb-2" />
                          <span className="font-display text-sm font-bold text-[#16263D]">
                            {scene.title}
                          </span>
                        </div>
                      )}
                    </div>

                    <div className="p-4 flex-1 flex flex-col justify-between gap-2 border-t-2 border-[#16263D]">
                      <div>
                        <h3 className="font-display text-base font-extrabold text-[#16263D] group-hover:text-[#2563EB] transition-colors">
                          {scene.title}
                        </h3>
                        <p className="text-xs text-[#354C6B] leading-relaxed mt-1">
                          {scene.caption}
                        </p>
                      </div>
                      <div
                        className={`inline-flex items-center gap-1 text-xs font-extrabold uppercase tracking-wide ${scene.accentClass} pt-1`}
                      >
                        <span>Inspect in portal</span>
                        <ArrowRight className="w-3.5 h-3.5 group-hover:translate-x-0.5 transition-transform" />
                      </div>
                    </div>
                  </button>
                );
              })}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};
