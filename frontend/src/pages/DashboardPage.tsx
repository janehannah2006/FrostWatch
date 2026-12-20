import React from 'react';
import { AlertCircle, CheckCircle2, X } from 'lucide-react';
import { AppHeader } from '../components/layout/AppHeader';
import { ShipmentOverviewCard } from '../components/shipment/ShipmentOverviewCard';
import { TemperatureChartPanel } from '../components/monitoring/TemperatureChartPanel';
import { RiskAssessmentPanel } from '../components/analysis/RiskAssessmentPanel';
import { AiAnalysisPanel } from '../components/analysis/AiAnalysisPanel';
import { ResponseOptionsPanel } from '../components/decisions/ResponseOptionsPanel';
import { DecisionApprovalPanel } from '../components/decisions/DecisionApprovalPanel';
import { DecisionHistoryPanel } from '../components/decisions/DecisionHistoryPanel';
import { useFrostwatchDashboard } from '../hooks/useFrostwatchDashboard';

export const DashboardPage: React.FC = () => {
  const {
    shipment,
    latestReading,
    readings,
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
    errorMessage,
    setErrorMessage,
    approvalError,
    replayBanner,
    setReplayBanner,
    latestSavedDecision,
    replayFogScenario,
    triggerAiAnalysis,
    submitApproval,
  } = useFrostwatchDashboard('FW-001');

  return (
    <div className="min-h-screen bg-[#F4F7FB] text-[#26364A]">
      <AppHeader
        shipment={shipment}
        riskAssessment={riskAssessment}
        replaying={replaying}
        onReplayScenario={() => void replayFogScenario()}
      />

      <main className="mx-auto max-w-7xl space-y-6 px-4 py-6 sm:px-6 lg:px-8">
        {errorMessage && (
          <div
            role="alert"
            className="flex items-start justify-between gap-3 rounded-2xl border border-[#EBA8A8] bg-[#FCE6E6] p-4 text-sm text-[#7F2424] shadow-sm"
          >
            <div className="flex items-start gap-3">
              <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-[#D14B4B]" />
              <div>
                <div className="font-bold">Backend Communication Error</div>
                <p className="mt-0.5">{errorMessage}</p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => setErrorMessage(null)}
              aria-label="Dismiss error"
              className="rounded-lg p-1 text-[#7F2424] transition hover:bg-white/60"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        )}

        {replayBanner && (
          <div
            role="status"
            className="flex items-start justify-between gap-3 rounded-2xl border border-[#83CFC1] bg-[#E4F4EA] p-4 text-sm text-[#1E4F34] shadow-sm"
          >
            <div className="flex items-start gap-3">
              <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-[#2B7A4B]" />
              <div>
                <div className="font-bold">Scenario Replay Ready</div>
                <p className="mt-0.5 text-xs">{replayBanner}</p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => setReplayBanner(null)}
              aria-label="Dismiss status message"
              className="rounded-lg p-1 text-[#1E4F34] transition hover:bg-white/60"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        )}

        {loading && !shipment ? (
          <div className="rounded-2xl border border-[#C5DAFA] bg-[#EAF2FF] p-12 text-center shadow-sm">
            <div className="text-sm font-semibold text-[#26364A]">
              Loading Frostwatch telemetry and deterministic risk evaluation...
            </div>
          </div>
        ) : (
          shipment && (
            <>
              <ShipmentOverviewCard
                shipment={shipment}
                latestReading={latestReading}
                riskAssessment={riskAssessment}
              />

              <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
                <div className="xl:col-span-7">
                  <TemperatureChartPanel
                    readings={readings}
                    minTemp={shipment.min_temp}
                    maxTemp={shipment.max_temp}
                  />
                </div>
                <div className="xl:col-span-5">
                  {riskAssessment && (
                    <RiskAssessmentPanel assessment={riskAssessment} />
                  )}
                </div>
              </div>

              <AiAnalysisPanel
                analysis={agentAnalysis}
                analyzing={analyzing}
                onTriggerAnalysis={() => void triggerAiAnalysis()}
              />

              <ResponseOptionsPanel
                options={responseOptions}
                selectedOption={selectedOption}
                disabled={latestSavedDecision !== null}
                onSelectOption={setSelectedOption}
              />

              <DecisionApprovalPanel
                shipment={shipment}
                riskAssessment={riskAssessment}
                selectedOption={selectedOption}
                options={responseOptions}
                latestSavedDecision={latestSavedDecision}
                submitting={submittingDecision}
                approvalError={approvalError}
                onSubmitApproval={submitApproval}
              />

              <DecisionHistoryPanel decisions={decisions} />

              <footer className="rounded-xl border border-[#DCE6F5] bg-white/80 px-5 py-3 text-center text-xs text-[#68788C]">
                Frostwatch is a decision-support tool. It never independently declares
                vaccines safe for administration; follow product-specific immunization
                guidelines and supervisor verification.
              </footer>
            </>
          )
        )}
      </main>
    </div>
  );
};
