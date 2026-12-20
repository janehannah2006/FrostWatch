import React from 'react';
import { RefreshCw, ShieldAlert } from 'lucide-react';
import { RiskAssessment, Shipment } from '../../types/frostwatch';
import { getRiskBadgeTheme } from '../../utils/formatters';

interface AppHeaderProps {
  shipment: Shipment | null;
  riskAssessment: RiskAssessment | null;
  replaying: boolean;
  onReplayScenario: () => void;
}

export const AppHeader: React.FC<AppHeaderProps> = ({
  shipment,
  riskAssessment,
  replaying,
  onReplayScenario,
}) => {
  const riskTheme = getRiskBadgeTheme(riskAssessment?.risk_state);

  return (
    <header className="sticky top-0 z-20 border-b border-[#DCE6F5] bg-white/95 backdrop-blur-sm">
      <div className="mx-auto flex max-w-7xl flex-col gap-4 px-4 py-4 sm:px-6 lg:flex-row lg:items-center lg:justify-between lg:px-8">
        <div className="flex items-center gap-3.5">
          <div
            className="flex h-12 w-12 shrink-0 items-center justify-center rounded-xl border border-[#B9D1F5] bg-[#EAF2FF] text-[#26364A] shadow-sm"
            aria-hidden="true"
          >
            <svg
              viewBox="0 0 24 24"
              className="h-6 w-6 text-[#3E6EB8]"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.9"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <path d="M12 2v20M4.93 6.5l14.14 11M19.07 6.5L4.93 17.5" />
              <path d="M9.5 3.5L12 6l2.5-2.5M9.5 20.5L12 18l2.5 2.5" />
              <circle cx="12" cy="12" r="2.2" fill="currentColor" stroke="none" />
            </svg>
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="text-xl font-bold tracking-tight text-[#26364A]">
                FROSTWATCH
              </h1>
              {shipment?.is_simulated !== false && (
                <span className="inline-flex items-center gap-1.5 rounded-full border border-[#83CFC1] bg-[#E3F5F2] px-2.5 py-0.5 text-xs font-semibold uppercase tracking-wide text-[#1D544B]">
                  <ShieldAlert className="h-3.5 w-3.5" />
                  Simulated Data
                </span>
              )}
            </div>
            <p className="text-sm text-[#68788C]">
              Winter Vaccine Cold-Chain Monitoring &amp; Decision Support
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {shipment && (
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center rounded-lg border border-[#C5DAFA] bg-[#EAF2FF] px-3 py-1.5 text-xs font-medium text-[#26364A]">
                Shipment Status:{' '}
                <strong className="ml-1.5 font-semibold">
                  {shipment.status.replace(/_/g, ' ')}
                </strong>
              </span>
              {riskAssessment && (
                <span
                  className={`inline-flex items-center gap-2 rounded-lg border px-3 py-1.5 text-xs font-semibold ${riskTheme.bg} ${riskTheme.border} ${riskTheme.text}`}
                >
                  <span className={`h-2 w-2 rounded-full ${riskTheme.dot}`} />
                  {riskAssessment.risk_state}
                </span>
              )}
            </div>
          )}

          <button
            type="button"
            onClick={onReplayScenario}
            disabled={replaying}
            className="inline-flex items-center gap-2 rounded-lg border border-[#5D8FE0] bg-[#7CA6E8] px-4 py-2 text-sm font-semibold text-[#182536] shadow-sm transition hover:bg-[#6A97E0] focus:outline-none focus:ring-2 focus:ring-[#7CA6E8] focus:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60"
          >
            <RefreshCw className={`h-4 w-4 ${replaying ? 'animate-spin' : ''}`} />
            {replaying ? 'Replaying Scenario...' : 'Replay Fog Scenario'}
          </button>
        </div>
      </div>
    </header>
  );
};
