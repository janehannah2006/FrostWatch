import { useState } from 'react';
import { Navbar, SitePageTab } from './components/Navbar';
import { HeroSection } from './components/HeroSection';
import { AboutAndWorkflowSection } from './components/AboutAndWorkflowSection';
import {
  OperationalDashboard,
  PortalTabId,
} from './components/OperationalDashboard';
import { SiteFooter } from './components/SiteFooter';
import { useFrostwatchDashboard } from './hooks/useFrostwatchDashboard';

export default function App() {
  const [activePage, setActivePage] = useState<SitePageTab>('home');
  const [dashboardTab, setDashboardTab] = useState<PortalTabId>('overview');

  const {
    shipment,
    latestReading,
    readings,
    hardwareStatus,
    hardwareReadings,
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
    simSubmitting,
    simStatus,
    simPreset,
    simStepIndex,
    errorMessage,
    approvalError,
    setApprovalError,
    replayBanner,
    latestSavedDecision,
    replayFogScenario,
    startLiveSimulation,
    pauseSimulation,
    resumeSimulation,
    resetSimulation,
    submitManualSimulatedReading,
    saveConfiguredBoundaries,
    triggerAiAnalysis,
    submitApproval,
  } = useFrostwatchDashboard('FW-001');

  const handleSelectPage = (page: SitePageTab) => {
    setActivePage(page);
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const handleOpenDashboard = (tab: PortalTabId = 'overview') => {
    setDashboardTab(tab);
    setActivePage('dashboard');
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  return (
    <div className="min-h-screen frost-snowflake-canvas text-[#16263D] flex flex-col">
      <Navbar
        activePage={activePage}
        onSelectPage={handleSelectPage}
        shipment={shipment}
        latestReading={latestReading}
        riskAssessment={riskAssessment}
      />

      <main className="flex-1 flex flex-col">
        {activePage === 'home' && (
          <HeroSection
            onExplore={() => handleSelectPage('about-workflow')}
            onViewDashboard={handleOpenDashboard}
            shipment={shipment}
            readings={readings}
            latestReading={latestReading}
            riskAssessment={riskAssessment}
          />
        )}

        {activePage === 'about-workflow' && (
          <AboutAndWorkflowSection
            onOpenDashboard={handleOpenDashboard}
            shipment={shipment}
            readings={readings}
            latestReading={latestReading}
            riskAssessment={riskAssessment}
          />
        )}

        {activePage === 'dashboard' && (
          <OperationalDashboard
            initialTab={dashboardTab}
            shipment={shipment}
            latestReading={latestReading}
            readings={readings}
            hardwareStatus={hardwareStatus}
            hardwareReadings={hardwareReadings}
            riskAssessment={riskAssessment}
            responseOptions={responseOptions}
            agentAnalysis={agentAnalysis}
            decisions={decisions}
            selectedOption={selectedOption}
            onSelectOption={setSelectedOption}
            loading={loading}
            replaying={replaying}
            analyzing={analyzing}
            submittingDecision={submittingDecision}
            simSubmitting={simSubmitting}
            simStatus={simStatus}
            simPreset={simPreset}
            simStepIndex={simStepIndex}
            errorMessage={errorMessage}
            approvalError={approvalError}
            setApprovalError={setApprovalError}
            replayBanner={replayBanner}
            latestSavedDecision={latestSavedDecision}
            onReplayScenario={replayFogScenario}
            onStartLiveSimulation={startLiveSimulation}
            onPauseSimulation={pauseSimulation}
            onResumeSimulation={resumeSimulation}
            onResetSimulation={resetSimulation}
            onSubmitManualSimulatedReading={submitManualSimulatedReading}
            onSaveBoundaries={saveConfiguredBoundaries}
            onTriggerAnalysis={triggerAiAnalysis}
            onSubmitApproval={submitApproval}
          />
        )}
      </main>

      <SiteFooter onSelectPage={handleSelectPage} />
    </div>
  );
}
