import React from 'react';
import { motion } from 'motion/react';
import { ArrowRight } from 'lucide-react';
import { Reading, RiskAssessment, Shipment } from '../types/frostwatch';

export type SitePageTab = 'home' | 'about-workflow' | 'dashboard';

interface NavbarProps {
  activePage: SitePageTab;
  onSelectPage: (page: SitePageTab) => void;
  shipment?: Shipment | null;
  latestReading?: Reading | null;
  riskAssessment?: RiskAssessment | null;
}

const PAGE_TABS: {
  id: SitePageTab;
  label: string;
}[] = [
  { id: 'home', label: 'Overview' },
  { id: 'about-workflow', label: 'About & How It Works' },
  { id: 'dashboard', label: 'Live Dashboard' },
];

export const Navbar: React.FC<NavbarProps> = ({
  activePage,
  onSelectPage,
  shipment,
  latestReading,
  riskAssessment,
}) => {
  const payloadLabel =
    latestReading !== null && latestReading !== undefined
      ? `${latestReading.temp_c.toFixed(1)}°C PAYLOAD`
      : 'TELEMETRY PENDING';
  const riskLabel = riskAssessment
    ? riskAssessment.risk_state.toUpperCase()
    : 'RISK CHECK READY';
  const delayLabel = shipment
    ? `${shipment.delay_minutes}-MINUTE WINTER FOG DELAY`
    : 'WINTER FOG DELAY MONITOR';
  const ambientLabel =
    latestReading !== null && latestReading !== undefined
      ? `AMBIENT AIR ${latestReading.ambient_c.toFixed(1)}°C`
      : 'AMBIENT TELEMETRY MONITORING';
  const sourceLabel = 'SIMULATED TELEMETRY';

  const tickerItems = [
    `TEMPERATURE MONITORING · ${payloadLabel} · ${riskLabel}`,
    `${delayLabel} · ${shipment?.shipment_id ?? 'FW-001'}`,
    `SOURCE: ${sourceLabel} · DETERMINISTIC BOUNDARY ENGINE`,
    ambientLabel,
    'HUMAN-VERIFIED ACTIONS · AUDIT SIGN-OFF LOGGED IN IST',
  ];

  return (
    <>
      <header className="sticky top-0 z-40 bg-white/95 backdrop-blur-md border-b-2 border-[#16263D]">
        <div className="max-w-[1280px] mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between gap-4 sm:gap-8">
          <button
            type="button"
            onClick={() => onSelectPage('home')}
            className="flex items-center gap-2.5 shrink-0 cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#2563EB] rounded-lg"
          >
            <span
              className="w-9 h-9 rounded-lg bg-[#EFF6FF] border-2 border-[#16263D] shadow-[2px_2px_0px_#2563EB] flex items-center justify-center shrink-0"
              aria-hidden="true"
            >
              <svg
                width="18"
                height="18"
                viewBox="0 0 24 24"
                fill="none"
                xmlns="http://www.w3.org/2000/svg"
              >
                <path
                  d="M12 2V22M3.34 7L20.66 17M20.66 7L3.34 17"
                  stroke="#16263D"
                  strokeWidth="2"
                  strokeLinecap="round"
                />
                <path
                  d="M9.5 4.2L12 6.6L14.5 4.2M9.5 19.8L12 17.4L14.5 19.8M4.1 9.8L7.3 9.3L6.2 6.2M19.9 14.2L16.7 14.7L17.8 17.8M17.8 6.2L16.7 9.3L19.9 9.8M6.2 17.8L7.3 14.7L4.1 14.2"
                  stroke="#2563EB"
                  strokeWidth="1.6"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
                <circle
                  cx="12"
                  cy="12"
                  r="2.2"
                  fill="#FFFFFF"
                  stroke="#0D9488"
                  strokeWidth="1.8"
                />
              </svg>
            </span>

            <span className="font-display text-lg font-black tracking-tight text-[#16263D] whitespace-nowrap shrink-0">
              FROSTWATCH
            </span>
          </button>

          <nav
            role="tablist"
            aria-label="Frostwatch sections"
            className="flex items-center gap-2 sm:gap-5 overflow-x-auto no-scrollbar"
          >
            {PAGE_TABS.map((tab) => {
              const isActive = activePage === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  role="tab"
                  aria-selected={isActive}
                  onClick={() => onSelectPage(tab.id)}
                  className={`relative py-2 px-1 text-xs sm:text-sm font-semibold transition-colors cursor-pointer whitespace-nowrap shrink-0 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#2563EB] ${
                    isActive
                      ? 'text-[#2563EB]'
                      : 'text-[#4C627D] hover:text-[#16263D]'
                  }`}
                >
                  <span>{tab.label}</span>
                  {isActive && (
                    <motion.span
                      layoutId="activeHeaderTabUnderline"
                      transition={{
                        type: 'spring',
                        stiffness: 440,
                        damping: 36,
                      }}
                      className="absolute left-0 right-0 -bottom-0.5 h-0.5 bg-[#2563EB]"
                      aria-hidden="true"
                    />
                  )}
                </button>
              );
            })}
          </nav>

          <div className="hidden md:flex items-center shrink-0">
            <button
              type="button"
              onClick={() => onSelectPage('dashboard')}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-[#BAE6FD] hover:bg-[#7DD3FC] text-xs font-extrabold tracking-wide uppercase text-[#16263D] border-2 border-[#16263D] shadow-[3px_3px_0px_#16263D] hover:translate-x-[1px] hover:translate-y-[1px] hover:shadow-[2px_2px_0px_#16263D] transition-all cursor-pointer whitespace-nowrap shrink-0"
            >
              <span>Open Portal</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      </header>

      <div className="bg-[#101B2D] text-[#E2ECFA] border-b-2 border-[#16263D] overflow-hidden frost-marquee-container">
        <button
          type="button"
          onClick={() => onSelectPage('dashboard')}
          className="w-full py-2 text-left cursor-pointer focus-visible:outline-2 focus-visible:outline-white"
          aria-label="Cold-chain live highlights, click to open dashboard"
        >
          <div className="frost-marquee-track items-center gap-6 px-4">
            {[0, 1].map((dup) => (
              <div
                key={dup}
                className="flex items-center gap-6 shrink-0"
                aria-hidden={dup === 1}
              >
                {tickerItems.map((text, idx) => (
                  <React.Fragment key={`${dup}-${idx}`}>
                    <span className="font-mono text-[11px] font-semibold tracking-wider text-[#E2ECFA] whitespace-nowrap">
                      {text}
                    </span>
                    <span
                      aria-hidden="true"
                      className="text-[#38BDF8] text-xs leading-none"
                    >
                      ◇
                    </span>
                  </React.Fragment>
                ))}
              </div>
            ))}
          </div>
        </button>
      </div>
    </>
  );
};
