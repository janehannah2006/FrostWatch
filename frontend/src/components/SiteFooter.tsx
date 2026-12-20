import React from 'react';
import { ShieldAlert, ArrowUpRight, Thermometer, BrainCircuit, UserCheck } from 'lucide-react';
import { SitePageTab } from './Navbar';

interface SiteFooterProps {
  onSelectPage: (page: SitePageTab) => void;
}

const FOOTER_DISCLAIMER =
  'Frostwatch is a decision-support platform. It does not independently determine vaccine viability or authorize administration. Product-specific guidance and authorized human verification remain essential.';

export const SiteFooter: React.FC<SiteFooterProps> = ({ onSelectPage }) => {
  return (
    <footer className="bg-[#05080F] text-slate-200 border-t border-[#1A2740]">
      <div className="max-w-[1280px] mx-auto px-4 sm:px-6 lg:px-8 py-10 sm:py-12">
        <div className="grid grid-cols-1 md:grid-cols-12 gap-8 pb-8 border-b border-slate-800/90">
          <div className="md:col-span-5 space-y-3">
            <div className="flex items-center gap-2.5">
              <span
                className="w-8 h-8 rounded-lg bg-slate-900 border border-slate-700 flex items-center justify-center shrink-0"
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
                    stroke="#60A5FA"
                    strokeWidth="2"
                    strokeLinecap="round"
                  />
                  <circle
                    cx="12"
                    cy="12"
                    r="2.2"
                    fill="#090D16"
                    stroke="#2DD4BF"
                    strokeWidth="1.8"
                  />
                </svg>
              </span>
              <span className="font-display text-base font-extrabold tracking-tight text-white">
                FROSTWATCH
              </span>
              <span className="text-[11px] font-mono text-teal-300 bg-teal-500/10 border border-teal-400/25 px-2 py-0.5 rounded">
                Cold-Chain Platform
              </span>
            </div>
            <p className="text-sm text-slate-400 leading-relaxed">
              Winter vaccine cold-chain monitoring and operational decision-support
              platform designed for rural health workers facing severe winter fog
              and transit delays.
            </p>
          </div>

          <div className="md:col-span-4 space-y-2.5">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              Platform Architecture
            </h3>
            <ul className="space-y-2 text-xs text-slate-300">
              <li className="flex items-center gap-2">
                <Thermometer className="w-3.5 h-3.5 text-sky-400 shrink-0" />
                <span>2.0°C–8.0°C Illustrative Thermal Boundary Telemetry</span>
              </li>
              <li className="flex items-center gap-2">
                <BrainCircuit className="w-3.5 h-3.5 text-indigo-400 shrink-0" />
                <span>Strands Agents + Amazon Bedrock Interface (Phase 2)</span>
              </li>
              <li className="flex items-center gap-2">
                <UserCheck className="w-3.5 h-3.5 text-teal-400 shrink-0" />
                <span>Human-Approved Audit Decision Logging</span>
              </li>
            </ul>
          </div>

          <div className="md:col-span-3 space-y-2.5">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              Explore Sections
            </h3>
            <div className="flex flex-col items-start gap-2 text-sm">
              <button
                type="button"
                onClick={() => onSelectPage('home')}
                className="text-slate-300 hover:text-white transition-colors cursor-pointer"
              >
                Overview
              </button>
              <button
                type="button"
                onClick={() => onSelectPage('about-workflow')}
                className="text-slate-300 hover:text-white transition-colors cursor-pointer"
              >
                About &amp; How It Works
              </button>
              <button
                type="button"
                onClick={() => onSelectPage('dashboard')}
                className="inline-flex items-center gap-1 text-sky-400 hover:text-sky-300 font-semibold transition-colors cursor-pointer"
              >
                <span>Live Dashboard</span>
                <ArrowUpRight className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        </div>

        <div className="pt-6 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="flex items-start sm:items-center gap-2.5 text-xs text-slate-400 leading-relaxed max-w-3xl">
            <ShieldAlert className="w-4 h-4 text-amber-400 shrink-0 mt-0.5 sm:mt-0" />
            <p>{FOOTER_DISCLAIMER}</p>
          </div>
          <span className="text-xs font-mono text-slate-500 whitespace-nowrap shrink-0">
            FROSTWATCH · Healthcare Operations
          </span>
        </div>
      </div>
    </footer>
  );
};
