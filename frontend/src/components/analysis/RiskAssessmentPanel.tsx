import React from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  HelpCircle,
  Minus,
  ShieldCheck,
  TrendingDown,
  TrendingUp,
} from 'lucide-react';
import { RiskAssessment } from '../../types/frostwatch';
import { formatISTDateTime, getRiskBadgeTheme } from '../../utils/formatters';

interface RiskAssessmentPanelProps {
  assessment: RiskAssessment;
}

export const RiskAssessmentPanel: React.FC<RiskAssessmentPanelProps> = ({
  assessment,
}) => {
  const theme = getRiskBadgeTheme(assessment.risk_state);
  const excursions = Array.isArray(assessment.excursions_detected)
    ? assessment.excursions_detected
    : [];
  const evidenceList = Array.isArray(assessment.available_evidence)
    ? assessment.available_evidence
    : [];
  const missingList = Array.isArray(assessment.missing_information)
    ? assessment.missing_information
    : [];
  const limitationsList = Array.isArray(assessment.limitations)
    ? assessment.limitations
    : [];
  const trendDirection =
    assessment.temperature_trend?.direction ?? 'insufficient_data';
  const trendRate = assessment.temperature_trend?.rate_c_per_hour ?? null;

  const renderTrendIcon = () => {
    switch (trendDirection) {
      case 'cooling':
        return <TrendingDown className="h-4 w-4 text-[#3B64A6]" />;
      case 'warming':
        return <TrendingUp className="h-4 w-4 text-[#8C5A08]" />;
      case 'stable':
        return <Minus className="h-4 w-4 text-[#2E8273]" />;
      default:
        return <HelpCircle className="h-4 w-4 text-[#68788C]" />;
    }
  };

  const excursionTileTheme =
    excursions.length > 0
      ? 'border-[#EBA8A8] bg-[#FCE6E6]'
      : assessment.is_stale
        ? 'border-[#EBC87B] bg-[#FFF1D6]'
        : 'border-[#A7DCBC] bg-[#E4F4EA]';

  return (
    <section
      aria-labelledby="risk-assessment-heading"
      className="flex h-full flex-col overflow-hidden rounded-2xl border border-[#DCE6F5] bg-white shadow-sm"
    >
      <div className="flex flex-col gap-3 border-b border-[#DCE6F5] bg-[#EAF2FF]/55 px-6 py-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-[#3B64A6]">
            <ShieldCheck className="h-4 w-4" />
            Deterministic Risk Assessment
          </div>
          <h3
            id="risk-assessment-heading"
            className="mt-1 text-lg font-bold text-[#26364A]"
          >
            Rule-Based Boundary Evaluation
          </h3>
        </div>

        <span
          className={`inline-flex items-center gap-2 self-start rounded-lg border px-3 py-1.5 text-xs font-bold ${theme.bg} ${theme.border} ${theme.text}`}
        >
          <span className={`h-2.5 w-2.5 rounded-full ${theme.dot}`} />
          {assessment.risk_state}
        </span>
      </div>

      <div className="flex flex-1 flex-col justify-between p-6">
        <div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div className="rounded-xl border border-[#C5DAFA] bg-[#EAF2FF] p-3.5">
              <div className="text-xs font-semibold text-[#68788C]">
                Temperature Trend
              </div>
              <div className="mt-1.5 flex items-center gap-2 text-sm font-bold capitalize text-[#26364A]">
                {renderTrendIcon()}
                <span>{trendDirection.replace(/_/g, ' ')}</span>
              </div>
              <div className="mt-1 text-xs font-medium text-[#68788C]">
                {typeof trendRate === 'number'
                  ? `${trendRate >= 0 ? '+' : ''}${trendRate.toFixed(2)}°C / hr`
                  : 'Insufficient samples'}
              </div>
            </div>

            <div className="rounded-xl border border-[#DCE6F5] bg-[#F4F7FB] p-3.5">
              <div className="text-xs font-semibold text-[#68788C]">
                Distance to Limits
              </div>
              <div className="mt-1.5 text-sm font-bold text-[#26364A]">
                Min ({assessment.configured_min_c.toFixed(1)}°C):{' '}
                {assessment.distance_to_min_c !== null
                  ? `${assessment.distance_to_min_c >= 0 ? '+' : ''}${assessment.distance_to_min_c.toFixed(1)}°C`
                  : '—'}
              </div>
              <div className="mt-1 text-xs font-medium text-[#68788C]">
                Max ({assessment.configured_max_c.toFixed(1)}°C):{' '}
                {assessment.distance_to_max_c !== null
                  ? `${assessment.distance_to_max_c >= 0 ? '+' : ''}${assessment.distance_to_max_c.toFixed(1)}°C`
                  : '—'}
              </div>
            </div>

            <div className={`rounded-xl border p-3.5 ${excursionTileTheme}`}>
              <div className="text-xs font-semibold text-[#68788C]">
                Excursions &amp; Freshness
              </div>
              <div className="mt-1.5 text-sm font-bold text-[#26364A]">
                {excursions.length} excursion(s)
              </div>
              <div className="mt-1 text-xs font-medium text-[#26364A]/80">
                {assessment.is_stale ? 'Stale data' : 'Current'} ·{' '}
                {assessment.reading_count} reading(s)
              </div>
            </div>
          </div>

          <div className="mt-4 space-y-3">
            <div className="rounded-xl border border-[#B7DFC7] bg-[#E4F4EA]/65 p-4">
              <h4 className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-[#1E4F34]">
                <CheckCircle2 className="h-4 w-4 text-[#2B7A4B]" />
                Available Evidence
              </h4>
              <ul className="mt-2 space-y-1.5 text-xs leading-relaxed text-[#26364A]">
                {evidenceList.map((item, idx) => (
                  <li key={idx} className="flex items-start gap-2">
                    <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-[#359460]" />
                    <span>{item}</span>
                  </li>
                ))}
              </ul>
            </div>

            <div className="rounded-xl border border-[#EBC87B] bg-[#FFF1D6]/75 p-4">
              <h4 className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-[#6A450A]">
                <AlertTriangle className="h-4 w-4 text-[#B97212]" />
                Missing Information &amp; Limitations
              </h4>
              <ul className="mt-2 space-y-1.5 text-xs leading-relaxed text-[#26364A]">
                {missingList.map((item, idx) => (
                  <li key={`miss-${idx}`} className="flex items-start gap-2">
                    <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-[#D68B1B]" />
                    <span>{item}</span>
                  </li>
                ))}
                {limitationsList.map((item, idx) => (
                  <li key={`lim-${idx}`} className="flex items-start gap-2 text-[#68788C]">
                    <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-[#68788C]" />
                    <span>{item}</span>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </div>

        <p className="mt-4 text-right text-xs text-[#68788C]">
          Evaluated at {formatISTDateTime(assessment.evaluated_at)}
        </p>
      </div>
    </section>
  );
};
