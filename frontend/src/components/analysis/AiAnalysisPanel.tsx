import React from 'react';
import { Bot, RefreshCw, Sparkles, Wrench } from 'lucide-react';
import { AgentAnalysisResult } from '../../types/frostwatch';
import { formatISTDateTime } from '../../utils/formatters';

interface AiAnalysisPanelProps {
  analysis: AgentAnalysisResult | null;
  analyzing: boolean;
  onTriggerAnalysis: () => void;
}

export const AiAnalysisPanel: React.FC<AiAnalysisPanelProps> = ({
  analysis,
  analyzing,
  onTriggerAnalysis,
}) => {
  const isConfigured = analysis?.configured === true && analysis.status === 'completed';
  const isError = analysis?.status === 'error';

  return (
    <section
      aria-labelledby="ai-analysis-heading"
      className="overflow-hidden rounded-2xl border border-[#D4C2FA] bg-[#F0EAFF] shadow-sm"
    >
      <div className="flex flex-col gap-3 border-b border-[#DDD0FA] bg-[#E8DFFE]/70 px-6 py-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-[#553C8B]">
            <Bot className="h-4 w-4" />
            AI-Assisted Analysis (Strands Agents + Groq API)
          </div>
          <h3
            id="ai-analysis-heading"
            className="mt-1 text-lg font-bold text-[#26364A]"
          >
            Operational Reasoning &amp; Evidence Synthesis
          </h3>
        </div>

        <button
          type="button"
          onClick={onTriggerAnalysis}
          disabled={analyzing}
          className="inline-flex items-center gap-2 self-start rounded-lg border border-[#C6B2F7] bg-white px-3.5 py-2 text-xs font-semibold text-[#26364A] shadow-sm transition hover:bg-[#FAF7FF] focus:outline-none focus:ring-2 focus:ring-[#9E80E8] disabled:cursor-not-allowed disabled:opacity-60"
        >
          <RefreshCw className={`h-3.5 w-3.5 text-[#553C8B] ${analyzing ? 'animate-spin' : ''}`} />
          {analyzing ? 'Verifying Endpoint...' : 'Verify Agent Endpoint'}
        </button>
      </div>

      <div className="p-6">
        {!isConfigured ? (
          <div className="space-y-4">
            <div
              className={`flex flex-col gap-3 rounded-xl border p-4 sm:flex-row sm:items-start ${
                isError
                  ? 'border-[#FECDD3] bg-[#FFF1F2]'
                  : 'border-[#D4C2FA] bg-white/90'
              }`}
            >
              <div
                className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border ${
                  isError
                    ? 'border-[#FECDD3] bg-white text-[#E11D48]'
                    : 'border-[#D4C2FA] bg-[#F0EAFF] text-[#553C8B]'
                }`}
              >
                <Wrench className="h-5 w-5" />
              </div>
              <div className="flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span
                    className={`text-sm font-bold ${
                      isError ? 'text-[#881337]' : 'text-[#26364A]'
                    }`}
                  >
                    {isError ? 'AI Analysis Error' : 'AI Analysis Not Yet Configured'}
                  </span>
                  <span
                    className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-semibold ${
                      isError
                        ? 'border-[#FECDD3] bg-white text-[#9F1239]'
                        : 'border-[#C6B2F7] bg-[#F0EAFF] text-[#553C8B]'
                    }`}
                  >
                    <Sparkles className="h-3 w-3" />
                    {isError
                      ? analysis?.analysis_status ?? 'error'
                      : 'Groq API Integration Ready'}
                  </span>
                </div>
                <p
                  className={`mt-1.5 text-sm leading-relaxed ${
                    isError ? 'text-[#881337]/90' : 'text-[#26364A]/85'
                  }`}
                >
                  {analysis?.message ??
                    'Strands Agents + Groq API integration is available on demand. Deterministic risk evaluation, temperature monitoring, and human decision approval remain fully operational.'}
                </p>
                {analysis?.evaluated_at && (
                  <p className="mt-2 text-xs text-[#68788C]">
                    Contract verified at {formatISTDateTime(analysis.evaluated_at)} · Status:{' '}
                    <span className="font-mono font-semibold text-[#553C8B]">
                      {analysis.status}
                    </span>
                  </p>
                )}
              </div>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {[
                'Agent Findings',
                'Evidence Retrieved',
                'Temperature Trend Explanation',
                'Delay Analysis',
                'Operational Considerations',
                'Recommended Options & Limitations',
              ].map((slot) => (
                <div
                  key={slot}
                  className="rounded-xl border border-dashed border-[#CBB6F7] bg-white/65 p-3.5"
                >
                  <div className="text-xs font-bold text-[#26364A]">{slot}</div>
                  <div className="mt-1 text-xs text-[#68788C]">
                    Awaiting Strands + Groq API analysis trigger
                  </div>
                </div>
              ))}
            </div>
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <div className="rounded-xl border border-[#D4C2FA] bg-white p-4">
              <h4 className="text-xs font-bold uppercase text-[#553C8B]">
                Agent Findings
              </h4>
              <ul className="mt-2 space-y-1.5 text-sm text-[#26364A]">
                {(Array.isArray(analysis?.findings) ? analysis.findings : []).map((f, idx) => (
                  <li key={idx}>• {f}</li>
                ))}
              </ul>
            </div>
            <div className="rounded-xl border border-[#D4C2FA] bg-white p-4">
              <h4 className="text-xs font-bold uppercase text-[#553C8B]">
                Delay &amp; Trend Explanation
              </h4>
              <p className="mt-2 text-sm text-[#26364A]">
                {analysis.temperature_trend_explanation}
              </p>
              <p className="mt-2 text-sm text-[#26364A]">{analysis.delay_analysis}</p>
            </div>
          </div>
        )}
      </div>
    </section>
  );
};
