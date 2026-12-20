import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath, pathToFileURL } from 'node:url';
import esbuild from 'esbuild';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const FRONTEND_ROOT = path.resolve(__dirname, '..');

function createMockShipmentResponse() {
  return {
    shipment: {
      shipment_id: 'FW-001',
      vaccine_type: 'Illustrative vaccine shipment',
      min_temp: 2.0,
      max_temp: 8.0,
      status: 'DELAYED_IN_FOG',
      eta: '2026-12-17T06:00:00Z',
      destination: 'Primary Health Centre Rampur, North India (Illustrative)',
      created_at: '2026-12-17T05:00:00Z',
      active_replay_id: 'replay-test-001',
      delay_minutes: 55,
      is_simulated: true,
      storage_range_note: '2–8°C configured for illustrative shipment only.',
    },
    latest_reading: {
      reading_id: 'rd-1',
      shipment_id: 'FW-001',
      replay_id: 'replay-test-001',
      timestamp: '2026-12-17T05:40:00Z',
      elapsed_minutes: 40,
      temp_c: 2.0,
      ambient_c: -3.0,
      reading_source: 'SIMULATED_FOG_SCENARIO',
    },
    readings_count: 1,
    configured_boundaries: { min_temp_c: 2.0, max_temp_c: 8.0, note: 'Illustrative' },
    response_options: [],
    hardware_status: {
      connected: false,
      status_label: 'DISCONNECTED',
      sensor_id: null,
      shipment_id: 'FW-001',
      reading_source: 'HARDWARE',
      last_reading_at: null,
      freshness_minutes: null,
      latest_temp_c: null,
      message: 'Disconnected',
    },
  };
}

function createMockRiskAssessment() {
  return {
    shipment_id: 'FW-001',
    replay_id: 'replay-test-001',
    evaluated_at: '2026-12-17T05:40:00Z',
    risk_state: 'At lower boundary',
    configured_min_c: 2.0,
    configured_max_c: 8.0,
    current_temp_c: 2.0,
    latest_reading_at: '2026-12-17T05:40:00Z',
    reading_age_minutes: 0.1,
    is_stale: false,
    reading_count: 1,
    distance_to_min_c: 0.0,
    distance_to_max_c: 6.0,
    temperature_trend: {
      direction: 'cooling',
      rate_c_per_minute: -0.08,
      rate_c_per_hour: -4.8,
      delta_c: -3.2,
      observation_window_minutes: 40,
      sample_count: 9,
    },
    excursions_detected: [],
    has_historical_excursion: false,
    gap_count: 0,
    available_evidence: [],
    missing_information: [],
    limitations: [],
  };
}

async function loadHookWithHarness(apiMock) {
  const hookHarnessPlugin = {
    name: 'hook-harness',
    setup(build) {
      build.onResolve({ filter: /^react$/ }, () => ({
        path: 'react-harness',
        namespace: 'harness',
      }));
      build.onResolve({ filter: /^axios$/ }, () => ({
        path: 'axios-harness',
        namespace: 'harness',
      }));
      build.onResolve({ filter: /\.\.\/services\/apiClient$/ }, () => ({
        path: 'api-harness',
        namespace: 'harness',
      }));
      build.onLoad({ filter: /^react-harness$/, namespace: 'harness' }, () => ({
        contents: `
          export const __harness = globalThis.__FROSTWATCH_REACT_HARNESS__;
          export const useState = (init) => __harness.useState(init);
          export const useRef = (init) => __harness.useRef(init);
          export const useCallback = (fn, deps) => __harness.useCallback(fn, deps);
          export const useEffect = (fn, deps) => __harness.useEffect(fn, deps);
        `,
        loader: 'js',
      }));
      build.onLoad({ filter: /^axios-harness$/, namespace: 'harness' }, () => ({
        contents: `
          export default { isAxiosError: () => false };
        `,
        loader: 'js',
      }));
      build.onLoad({ filter: /^api-harness$/, namespace: 'harness' }, () => ({
        contents: `
          export const frostwatchApi = globalThis.__FROSTWATCH_API_MOCK__;
          export const extractApiErrorMessage = (err) => (err && err.message) || 'Error';
        `,
        loader: 'js',
      }));
    },
  };

  const tmpFile = path.join(__dirname, `.tmp-hook-${Date.now()}.mjs`);
  await esbuild.build({
    entryPoints: [path.join(FRONTEND_ROOT, 'src/hooks/useFrostwatchDashboard.ts')],
    bundle: true,
    outfile: tmpFile,
    format: 'esm',
    platform: 'node',
    plugins: [hookHarnessPlugin],
  });

  const states = [];
  const refs = [];
  const callbacks = [];
  const effects = [];
  let stateIdx = 0;
  let refIdx = 0;
  let cbIdx = 0;
  let effIdx = 0;

  globalThis.window = {
    setInterval: () => 1,
    clearInterval: () => {},
  };
  globalThis.__FROSTWATCH_API_MOCK__ = apiMock;
  globalThis.__FROSTWATCH_REACT_HARNESS__ = {
    useState(init) {
      const idx = stateIdx++;
      if (!(idx in states)) {
        states[idx] = typeof init === 'function' ? init() : init;
      }
      const setter = (next) => {
        states[idx] = typeof next === 'function' ? next(states[idx]) : next;
      };
      return [states[idx], setter];
    },
    useRef(init) {
      const idx = refIdx++;
      if (!(idx in refs)) {
        refs[idx] = { current: init };
      }
      return refs[idx];
    },
    useCallback(fn) {
      const idx = cbIdx++;
      callbacks[idx] = fn;
      return fn;
    },
    useEffect(fn, deps) {
      const idx = effIdx++;
      effects[idx] = { fn, deps };
    },
  };

  const mod = await import(pathToFileURL(tmpFile).href);
  await fs.rm(tmpFile, { force: true });

  const renderHook = () => {
    stateIdx = 0;
    refIdx = 0;
    cbIdx = 0;
    effIdx = 0;
    return mod.useFrostwatchDashboard('FW-001');
  };

  return { renderHook, effects };
}

test('dashboard mount and simulation actions never call /analyze automatically; explicit trigger works', async () => {
  let analyzeCalls = 0;
  let nextAnalyzeResponse = {
    analysis: {
      shipment_id: 'FW-001',
      replay_id: 'replay-test-001',
      status: 'not_configured',
      configured: false,
      provider: 'Strands Agents + Amazon Bedrock',
      model_id: null,
      evaluated_at: '2026-12-17T05:40:00Z',
      message: 'AI analysis is disabled (FROSTWATCH_AI_ENABLED=false).',
      findings: [],
      evidence_retrieved: [],
      temperature_trend_explanation: null,
      delay_analysis: null,
      operational_considerations: [],
      recommended_options: [],
      uncertainty_and_limitations: [],
      required_setup_steps: ['Set FROSTWATCH_AI_ENABLED=true'],
    },
  };

  const apiMock = {
    async getShipment() {
      return createMockShipmentResponse();
    },
    async getReadings() {
      return {
        shipment_id: 'FW-001',
        replay_id: 'replay-test-001',
        is_simulated: true,
        order: 'asc',
        count: 1,
        readings: [createMockShipmentResponse().latest_reading],
      };
    },
    async getRisk() {
      return { assessment: createMockRiskAssessment() };
    },
    async getDecisions() {
      return { shipment_id: 'FW-001', count: 0, decisions: [] };
    },
    async startScenario() {
      return {
        message: 'Started',
        replay_id: 'replay-test-002',
        is_simulated: true,
        reading_source: 'SIMULATED_FOG_SCENARIO',
        readings_generated: 9,
        shipment: createMockShipmentResponse().shipment,
      };
    },
    async ingestSimulatedReading(_id, payload) {
      return {
        message: 'Persisted',
        reading: {
          ...createMockShipmentResponse().latest_reading,
          temp_c: payload.temp_c,
        },
        shipment: createMockShipmentResponse().shipment,
        assessment: createMockRiskAssessment(),
      };
    },
    async updateBoundaries() {
      return createMockShipmentResponse();
    },
    async analyzeShipment() {
      analyzeCalls += 1;
      return nextAnalyzeResponse;
    },
  };

  const { renderHook, effects } = await loadHookWithHarness(apiMock);

  // 1. Initial mount effect runs loadShipmentBundle -> 0 /analyze calls
  let hook = renderHook();
  effects[0].fn();
  await new Promise((resolve) => setTimeout(resolve, 20));
  hook = renderHook();
  assert.equal(analyzeCalls, 0);
  assert.equal(hook.agentAnalysis, null);
  assert.equal(hook.riskAssessment.risk_state, 'At lower boundary');

  // 2. Scenario replay -> 0 /analyze calls
  await hook.replayFogScenario();
  hook = renderHook();
  assert.equal(analyzeCalls, 0);
  assert.equal(hook.agentAnalysis, null);

  // 3. Live simulation start -> 0 /analyze calls
  await hook.startLiveSimulation('fog_delay', 2.0, 8.0);
  hook = renderHook();
  assert.equal(analyzeCalls, 0);

  // 4. Manual simulated reading -> 0 /analyze calls
  await hook.submitManualSimulatedReading({ temp_c: 2.5, ambient_c: -3.0 });
  hook = renderHook();
  assert.equal(analyzeCalls, 0);

  // 5. Boundary update -> 0 /analyze calls
  await hook.saveConfiguredBoundaries(1.5, 7.5);
  hook = renderHook();
  assert.equal(analyzeCalls, 0);

  // 6. Explicit user trigger -> calls /analyze once and shows disabled/not-configured state
  await hook.triggerAiAnalysis();
  hook = renderHook();
  assert.equal(analyzeCalls, 1);
  assert.equal(hook.agentAnalysis.status, 'not_configured');
  assert.equal(hook.agentAnalysis.configured, false);

  // 7. Explicit user trigger when configured -> updates agentAnalysis to completed
  nextAnalyzeResponse = {
    analysis: {
      ...nextAnalyzeResponse.analysis,
      status: 'completed',
      configured: true,
      model_id: 'test-model',
      message: 'Analysis completed.',
      findings: ['Shipment is at lower boundary (2.0C).'],
      temperature_trend_explanation: 'Cooling at -4.8C/hr.',
      delay_analysis: '55-minute delay leaves zero buffer.',
    },
  };
  await hook.triggerAiAnalysis();
  hook = renderHook();
  assert.equal(analyzeCalls, 2);
  assert.equal(hook.agentAnalysis.status, 'completed');
  assert.equal(hook.agentAnalysis.configured, true);
});

test('AiAnalysisPanel renders clear disabled/not-configured state before and after endpoint check', async () => {
  const tmpPanelFile = path.join(__dirname, `.tmp-panel-${Date.now()}.mjs`);
  await esbuild.build({
    entryPoints: [path.join(FRONTEND_ROOT, 'src/components/analysis/AiAnalysisPanel.tsx')],
    bundle: true,
    outfile: tmpPanelFile,
    format: 'esm',
    platform: 'node',
    external: ['react', 'react-dom', 'lucide-react'],
  });
  const { AiAnalysisPanel } = await import(pathToFileURL(tmpPanelFile).href);
  await fs.rm(tmpPanelFile, { force: true });

  const nullHtml = renderToStaticMarkup(
    React.createElement(AiAnalysisPanel, {
      analysis: null,
      analyzing: false,
      onTriggerAnalysis: () => {},
    })
  );
  assert.match(nullHtml, /AI Analysis Not Yet Configured/);
  assert.match(nullHtml, /Verify Agent Endpoint/);

  const disabledHtml = renderToStaticMarkup(
    React.createElement(AiAnalysisPanel, {
      analysis: {
        shipment_id: 'FW-001',
        replay_id: 'replay-test-001',
        status: 'not_configured',
        configured: false,
        provider: 'Strands Agents + Amazon Bedrock',
        model_id: null,
        evaluated_at: '2026-12-17T05:40:00Z',
        message: 'AI analysis is disabled (FROSTWATCH_AI_ENABLED=false).',
        findings: [],
        evidence_retrieved: [],
        temperature_trend_explanation: null,
        delay_analysis: null,
        operational_considerations: [],
        recommended_options: [],
        uncertainty_and_limitations: [],
        required_setup_steps: [],
      },
      analyzing: false,
      onTriggerAnalysis: () => {},
    })
  );
  assert.match(disabledHtml, /AI Analysis Not Yet Configured/);
  assert.match(disabledHtml, /FROSTWATCH_AI_ENABLED=false/);

  const errorHtml = renderToStaticMarkup(
    React.createElement(AiAnalysisPanel, {
      analysis: {
        shipment_id: 'FW-001',
        replay_id: 'replay-test-001',
        status: 'error',
        analysis_status: 'permission_error',
        configured: true,
        provider: 'Strands Agents + Amazon Bedrock',
        model_id: 'in.anthropic.claude-haiku-5-5',
        evaluated_at: '2026-12-17T05:40:00Z',
        message: 'Amazon Bedrock AWS Marketplace subscription or model access is required.',
        findings: [],
        evidence_retrieved: [],
        temperature_trend_explanation: null,
        delay_analysis: null,
        operational_considerations: [],
        recommended_options: [],
        uncertainty_and_limitations: [],
        required_setup_steps: [],
      },
      analyzing: false,
      onTriggerAnalysis: () => {},
    })
  );
  assert.match(errorHtml, /AI Analysis Error/);
  assert.match(errorHtml, /permission_error/);
  assert.match(errorHtml, /AWS Marketplace subscription/);
});

test('SimulationCentrePanel shows Winter Freeze Exposure preset, SIMULATED badge, and sub-zero reading', async () => {
  const tmpSimFile = path.join(__dirname, `.tmp-sim-${Date.now()}.mjs`);
  await esbuild.build({
    entryPoints: [path.join(FRONTEND_ROOT, 'src/components/SimulationCentrePanel.tsx')],
    bundle: true,
    outfile: tmpSimFile,
    format: 'esm',
    platform: 'node',
    external: ['react', 'react-dom', 'lucide-react'],
  });
  const { SimulationCentrePanel } = await import(pathToFileURL(tmpSimFile).href);
  await fs.rm(tmpSimFile, { force: true });

  const shipment = createMockShipmentResponse().shipment;
  const subZeroReading = {
    ...createMockShipmentResponse().latest_reading,
    temp_c: -0.6,
    ambient_c: -6.0,
    sensor_id: 'SIM-FREEZE_RISK',
  };
  const freezeRisk = {
    ...createMockRiskAssessment(),
    risk_state: 'Lower boundary excursion',
    current_temp_c: -0.6,
    distance_to_min_c: -2.6,
  };

  const html = renderToStaticMarkup(
    React.createElement(SimulationCentrePanel, {
      shipment,
      readings: [subZeroReading],
      riskAssessment: freezeRisk,
      simStatus: 'completed',
      simPreset: 'freeze_risk',
      simStepIndex: 9,
      simSubmitting: false,
      onStartLiveSimulation: async () => {},
      onPauseSimulation: () => {},
      onResumeSimulation: () => {},
      onResetSimulation: async () => {},
      onSubmitManualReading: async () => {},
      onSaveBoundaries: async () => true,
      onOpenMonitoring: () => {},
    })
  );

  assert.match(html, /Winter Freeze Exposure/);
  assert.match(
    html,
    /Simulate a delayed vaccine shipment exposed to severe sub-zero winter temperatures\./
  );
  assert.match(html, /SOURCE: SIMULATED/);
  assert.match(html, /-0\.6°C/);
  assert.match(html, /Lower boundary excursion/);
});

test('freeze_risk simulation calls backend preset and simulated ingestion APIs with sub-zero telemetry', async () => {
  const startCalls = [];
  const ingestCalls = [];
  let analyzeCalls = 0;

  const apiMock = {
    async getShipment() {
      return createMockShipmentResponse();
    },
    async getReadings() {
      return {
        shipment_id: 'FW-001',
        replay_id: 'replay-freeze-001',
        is_simulated: true,
        order: 'asc',
        count: 1,
        readings: [
          {
            ...createMockShipmentResponse().latest_reading,
            temp_c: -0.6,
            ambient_c: -6.0,
          },
        ],
      };
    },
    async getRisk() {
      return {
        assessment: {
          ...createMockRiskAssessment(),
          risk_state: 'Lower boundary excursion',
          current_temp_c: -0.6,
          distance_to_min_c: -2.6,
        },
      };
    },
    async getDecisions() {
      return { shipment_id: 'FW-001', count: 0, decisions: [] };
    },
    async startScenario(payload) {
      startCalls.push(payload);
      return {
        message: 'Started',
        replay_id: 'replay-freeze-001',
        is_simulated: true,
        reading_source: 'SIMULATED_FOG_SCENARIO',
        readings_generated: payload?.preset === 'interactive' ? 0 : 9,
        shipment: createMockShipmentResponse().shipment,
      };
    },
    async ingestSimulatedReading(_id, payload) {
      ingestCalls.push(payload);
      return {
        message: 'Persisted',
        reading: {
          ...createMockShipmentResponse().latest_reading,
          temp_c: payload.temp_c,
          ambient_c: payload.ambient_c,
        },
        shipment: createMockShipmentResponse().shipment,
        assessment: createMockRiskAssessment(),
      };
    },
    async updateBoundaries() {
      return createMockShipmentResponse();
    },
    async analyzeShipment() {
      analyzeCalls += 1;
      throw new Error('Must not be called automatically');
    },
  };

  const { renderHook, effects } = await loadHookWithHarness(apiMock);
  let hook = renderHook();
  effects[0].fn();
  await new Promise((resolve) => setTimeout(resolve, 20));
  hook = renderHook();

  await hook.replayFogScenario({ preset: 'freeze_risk', minTemp: 2.0, maxTemp: 8.0 });
  assert.equal(startCalls[0].preset, 'freeze_risk');

  await hook.startLiveSimulation('freeze_risk', 2.0, 8.0);
  assert.equal(startCalls[1].preset, 'interactive');
  assert.equal(ingestCalls[0].temp_c, 5.0);
  assert.equal(ingestCalls[0].ambient_c, -4.5);
  assert.equal(ingestCalls[0].sensor_id, 'SIM-FREEZE_RISK');
  assert.equal(analyzeCalls, 0);
});

test('OperationalDashboard renders sub-zero readings, SIMULATED label, and deterministic risk on monitoring chart', async () => {
  const motionShimPlugin = {
    name: 'motion-shim',
    setup(build) {
      build.onResolve({ filter: /^motion\/react$/ }, () => ({
        path: 'motion-shim',
        namespace: 'shim',
      }));
      build.onLoad({ filter: /^motion-shim$/, namespace: 'shim' }, () => ({
        contents: `
          import React from 'react';
          export const motion = new Proxy({}, {
            get: (_target, prop) => ({ children, ...rest }) => React.createElement(prop, rest, children)
          });
        `,
        loader: 'js',
      }));
    },
  };

  const tmpDashFile = path.join(__dirname, `.tmp-dash-${Date.now()}.mjs`);
  await esbuild.build({
    entryPoints: [path.join(FRONTEND_ROOT, 'src/components/OperationalDashboard.tsx')],
    bundle: true,
    outfile: tmpDashFile,
    format: 'esm',
    platform: 'node',
    external: ['react', 'react-dom', 'lucide-react'],
    plugins: [motionShimPlugin],
  });
  const { OperationalDashboard } = await import(pathToFileURL(tmpDashFile).href);
  await fs.rm(tmpDashFile, { force: true });

  const base = createMockShipmentResponse().latest_reading;
  const freezeReadings = [5.0, 4.2, 3.5, 3.0, 2.4, 1.5, 0.5, -0.2, -0.6].map(
    (temp, idx) => ({
      ...base,
      reading_id: `rd-frz-${idx}`,
      elapsed_minutes: idx * 5,
      timestamp: new Date(Date.UTC(2026, 11, 17, 4, idx * 5, 0)).toISOString(),
      temp_c: temp,
      ambient_c: -6.0,
      sensor_id: 'SIM-FREEZE_RISK',
    })
  );

  const html = renderToStaticMarkup(
    React.createElement(OperationalDashboard, {
      initialTab: 'monitoring',
      shipment: {
        ...createMockShipmentResponse().shipment,
        status: 'DELAYED_SEVERE_WINTER',
      },
      latestReading: freezeReadings[freezeReadings.length - 1],
      readings: freezeReadings,
      riskAssessment: {
        ...createMockRiskAssessment(),
        risk_state: 'Lower boundary excursion',
        current_temp_c: -0.6,
        distance_to_min_c: -2.6,
      },
      responseOptions: [],
      agentAnalysis: null,
      decisions: [],
      selectedOption: 'SEND_BACKUP_EQUIPMENT',
      onSelectOption: () => {},
      loading: false,
      replaying: false,
      analyzing: false,
      submittingDecision: false,
      simSubmitting: false,
      simStatus: 'completed',
      simPreset: 'freeze_risk',
      simStepIndex: 9,
      errorMessage: null,
      approvalError: null,
      setApprovalError: () => {},
      replayBanner: null,
      latestSavedDecision: null,
      onReplayScenario: async () => {},
      onStartLiveSimulation: async () => {},
      onPauseSimulation: () => {},
      onResumeSimulation: () => {},
      onResetSimulation: async () => {},
      onSubmitManualSimulatedReading: async () => {},
      onSaveBoundaries: async () => true,
      onTriggerAnalysis: async () => {},
      onSubmitApproval: async () => null,
    })
  );

  assert.match(html, /VIEW: SIMULATED/);
  assert.match(html, /Lower boundary excursion/);
  assert.match(html, /-0\.2°C/);
  assert.match(html, /-0\.6°C/);
  assert.match(html, /-6\.0°C/);
  assert.match(html, /SIMULATED_FOG_SCENARIO/);

  const aiErrorHtml = renderToStaticMarkup(
    React.createElement(OperationalDashboard, {
      initialTab: 'ai-insights',
      shipment: createMockShipmentResponse().shipment,
      latestReading: freezeReadings[freezeReadings.length - 1],
      readings: freezeReadings,
      riskAssessment: createMockRiskAssessment(),
      responseOptions: [],
      agentAnalysis: {
        shipment_id: 'FW-001',
        replay_id: 'replay-test-001',
        status: 'error',
        analysis_status: 'model_unavailable',
        configured: true,
        provider: 'Strands Agents + Amazon Bedrock',
        model_id: 'in.anthropic.claude-haiku-5-5',
        evaluated_at: '2026-12-17T05:40:00Z',
        message: 'Amazon Bedrock throttled the request (ThrottlingException).',
        findings: [],
        evidence_retrieved: [],
        temperature_trend_explanation: null,
        delay_analysis: null,
        operational_considerations: [],
        recommended_options: [],
        uncertainty_and_limitations: [],
        required_setup_steps: [],
      },
      decisions: [],
      selectedOption: 'SEND_BACKUP_EQUIPMENT',
      onSelectOption: () => {},
      loading: false,
      replaying: false,
      analyzing: false,
      submittingDecision: false,
      simSubmitting: false,
      simStatus: 'completed',
      simPreset: 'freeze_risk',
      simStepIndex: 9,
      errorMessage: null,
      approvalError: null,
      setApprovalError: () => {},
      replayBanner: null,
      latestSavedDecision: null,
      onReplayScenario: async () => {},
      onStartLiveSimulation: async () => {},
      onPauseSimulation: () => {},
      onResumeSimulation: () => {},
      onResetSimulation: async () => {},
      onSubmitManualSimulatedReading: async () => {},
      onSaveBoundaries: async () => true,
      onTriggerAnalysis: async () => {},
      onSubmitApproval: async () => null,
    })
  );
  assert.match(aiErrorHtml, /AI Error \(model_unavailable\)/);
  assert.match(aiErrorHtml, /AI Analysis Error — model_unavailable/);
  assert.match(aiErrorHtml, /ThrottlingException/);
});

test('concurrent rapid button submissions are deduplicated while sequential submissions are preserved', async () => {
  let manualPostCount = 0;
  let replayPostCount = 0;
  let approvePostCount = 0;
  let resolveSlowManual;

  const apiMock = {
    async getShipment() {
      return createMockShipmentResponse();
    },
    async getReadings() {
      return {
        shipment_id: 'FW-001',
        replay_id: 'replay-test-001',
        is_simulated: true,
        order: 'asc',
        count: 1,
        readings: [createMockShipmentResponse().latest_reading],
      };
    },
    async getRisk() {
      return { assessment: createMockRiskAssessment() };
    },
    async getDecisions() {
      return { shipment_id: 'FW-001', count: approvePostCount, decisions: [] };
    },
    async startScenario() {
      replayPostCount += 1;
      await new Promise((r) => setTimeout(r, 15));
      return {
        message: 'Started',
        replay_id: `replay-seq-${replayPostCount}`,
        is_simulated: true,
        reading_source: 'SIMULATED_FOG_SCENARIO',
        readings_generated: 9,
        shipment: createMockShipmentResponse().shipment,
      };
    },
    async ingestSimulatedReading(_id, payload) {
      manualPostCount += 1;
      if (manualPostCount === 1) {
        await new Promise((resolve) => {
          resolveSlowManual = resolve;
        });
      }
      return {
        message: 'Persisted',
        reading: {
          ...createMockShipmentResponse().latest_reading,
          temp_c: payload.temp_c,
        },
        shipment: createMockShipmentResponse().shipment,
        assessment: createMockRiskAssessment(),
      };
    },
    async updateBoundaries() {
      return createMockShipmentResponse();
    },
    async approveDecision(_id, payload) {
      approvePostCount += 1;
      await new Promise((r) => setTimeout(r, 15));
      return {
        message: 'Approved',
        decision: {
          decision_id: `dec-${approvePostCount}`,
          shipment_id: 'FW-001',
          replay_id: payload.replay_id,
          selected_option: payload.selected_option,
          approved_by: payload.approved_by,
          approved_at: '2026-12-17T05:45:00Z',
          decision_status: 'APPROVED',
          risk_snapshot: {},
          notes: payload.notes ?? null,
        },
      };
    },
    async analyzeShipment() {
      throw new Error('Must not be called');
    },
  };

  const { renderHook, effects } = await loadHookWithHarness(apiMock);
  let hook = renderHook();
  effects[0].fn();
  await new Promise((resolve) => setTimeout(resolve, 20));
  hook = renderHook();

  // Rapid concurrent manual clicks while 1st request is in flight -> only 1 POST sent
  const firstPending = hook.submitManualSimulatedReading({ temp_c: 3.4, ambient_c: -3.0 });
  const duplicatePending = hook.submitManualSimulatedReading({ temp_c: 3.4, ambient_c: -3.0 });
  assert.equal(manualPostCount, 1);
  resolveSlowManual();
  const [firstRes, dupRes] = await Promise.all([firstPending, duplicatePending]);
  assert.ok(firstRes !== null);
  assert.equal(dupRes, null);
  assert.equal(manualPostCount, 1);

  // Subsequent intentional submission after 1st completed -> preserved
  hook = renderHook();
  const secondIntentional = await hook.submitManualSimulatedReading({
    temp_c: 1.8,
    ambient_c: -3.5,
  });
  assert.ok(secondIntentional !== null);
  assert.equal(manualPostCount, 2);

  // Concurrent replay clicks -> deduplicated to 1
  const [r1, r2] = await Promise.all([
    hook.replayFogScenario({ preset: 'fog_delay' }),
    hook.replayFogScenario({ preset: 'fog_delay' }),
  ]);
  assert.ok(r1 !== null);
  assert.equal(r2, null);
  assert.equal(replayPostCount, 1);

  // Concurrent approval clicks -> deduplicated to 1
  hook = renderHook();
  const [a1, a2] = await Promise.all([
    hook.submitApproval('ANM Priya Sharma'),
    hook.submitApproval('ANM Priya Sharma'),
  ]);
  assert.ok(a1 !== null);
  assert.equal(a2, null);
  assert.equal(approvePostCount, 1);
});

test('hook separates hardware telemetry from simulated telemetry and clears stale AI analysis on new replay', async () => {
  const baseResponse = createMockShipmentResponse();
  let activeReplayId = 'replay-alpha';

  const apiMock = {
    async getShipment() {
      return {
        ...baseResponse,
        shipment: {
          ...baseResponse.shipment,
          active_replay_id: activeReplayId,
        },
        hardware_status: {
          connected: false,
          status_label: 'STALE',
          sensor_id: 'DS18B20-HW',
          shipment_id: 'FW-001',
          reading_source: 'HARDWARE',
          last_reading_at: '2026-12-20T08:01:00Z',
          freshness_minutes: 95.0,
          latest_temp_c: 4.4,
          message: 'Last hardware reading recorded 95m ago (stale).',
        },
      };
    },
    async getReadings(_id, _order, source = 'SIMULATED') {
      if (source === 'HARDWARE') {
        return {
          shipment_id: 'FW-001',
          source_filter: 'HARDWARE',
          count: 1,
          readings: [
            {
              reading_id: 'hw-1',
              shipment_id: 'FW-001',
              replay_id: 'hardware',
              timestamp: '2026-12-20T08:01:00Z',
              elapsed_minutes: 0,
              temp_c: 4.4,
              ambient_c: 21.0,
              reading_source: 'HARDWARE',
              sensor_id: 'DS18B20-HW',
            },
          ],
        };
      }
      return {
        shipment_id: 'FW-001',
        active_replay_id: activeReplayId,
        source_filter: 'SIMULATED',
        count: 1,
        readings: [createMockShipmentResponse().latest_reading],
      };
    },
    async getRisk() {
      return {
        assessment: {
          ...createMockRiskAssessment(),
          replay_id: activeReplayId,
        },
      };
    },
    async getDecisions() {
      return { shipment_id: 'FW-001', count: 0, decisions: [] };
    },
    async startScenario() {
      activeReplayId = 'replay-beta';
      return {
        message: 'Started',
        replay_id: activeReplayId,
        preset: 'fog_delay',
        shipment_id: 'FW-001',
        readings_generated: 9,
        reading_source: 'SIMULATED',
      };
    },
    async ingestSimulatedReading(_id, payload) {
      return {
        message: 'Persisted',
        reading: {
          ...baseResponse.latest_reading,
          temp_c: payload.temp_c,
        },
        shipment: { ...baseResponse.shipment, active_replay_id: activeReplayId },
        assessment: { ...createMockRiskAssessment(), replay_id: activeReplayId },
      };
    },
    async updateBoundaries() {
      return baseResponse;
    },
    async approveDecision() {
      throw new Error('Unused');
    },
    async analyzeShipment() {
      return {
        analysis: {
          status: 'completed',
          configured: true,
          provider: 'Strands Agents + Groq API',
          model_id: 'openai/gpt-oss-20b',
          replay_id: activeReplayId,
          analysis_status: 'ok',
          message: 'Completed',
          shipment_id: 'FW-001',
          evaluated_at: '2026-12-20T10:00:00Z',
          deterministic_risk_state: 'At lower boundary',
          summary: 'Mocked analysis',
          findings: ['Within lower boundary'],
          evidence_retrieved: [],
          temperature_trend_explanation: 'Cooling at -4.8C/hr',
          delay_analysis: '55m fog delay',
          operational_considerations: [],
          recommended_options: [],
          missing_information: [],
          uncertainty_and_limitations: [],
          safety_notice: 'Advisory only',
          required_setup_steps: [],
          ai_interpretation: 'Monitor close to lower threshold.',
        },
      };
    },
  };

  const { renderHook, effects } = await loadHookWithHarness(apiMock);
  let hook = renderHook();
  effects[0].fn();
  await new Promise((resolve) => setTimeout(resolve, 25));
  hook = renderHook();

  assert.equal(hook.hardwareStatus?.sensor_id, 'DS18B20-HW');
  assert.equal(hook.hardwareStatus?.status_label, 'STALE');
  assert.equal(hook.hardwareReadings.length, 1);
  assert.equal(hook.hardwareReadings[0].reading_source, 'HARDWARE');
  assert.ok(hook.readings.every((r) => r.reading_source !== 'HARDWARE'));

  await hook.triggerAiAnalysis();
  hook = renderHook();
  assert.equal(hook.agentAnalysis?.replay_id, 'replay-alpha');

  // Starting a fresh scenario must invalidate prior replay's AI analysis
  await hook.replayFogScenario({ preset: 'fog_delay', ambientTemp: -4.0, delayMinutes: 70 });
  hook = renderHook();
  assert.equal(hook.shipment?.active_replay_id, 'replay-beta');
  assert.equal(hook.agentAnalysis, null);
});

test('UI components use Groq API architecture labels and contain no outdated Bedrock Phase 2 strings', async () => {
  const srcFiles = [
    path.resolve(FRONTEND_ROOT, 'src/components/OperationalDashboard.tsx'),
    path.resolve(FRONTEND_ROOT, 'src/components/HeroSection.tsx'),
    path.resolve(FRONTEND_ROOT, 'src/components/AboutAndWorkflowSection.tsx'),
    path.resolve(FRONTEND_ROOT, 'src/components/IntelligenceFlowDiagram.tsx'),
    path.resolve(FRONTEND_ROOT, 'src/components/SiteFooter.tsx'),
    path.resolve(FRONTEND_ROOT, 'src/components/analysis/AiAnalysisPanel.tsx'),
  ];
  for (const filePath of srcFiles) {
    const content = await fs.readFile(filePath, 'utf8');
    assert.equal(
      /Amazon Bedrock|Phase 2/i.test(content),
      false,
      `Found outdated Bedrock/Phase 2 copy in ${path.basename(filePath)}`
    );
  }
  const footerContent = await fs.readFile(
    path.resolve(FRONTEND_ROOT, 'src/components/SiteFooter.tsx'),
    'utf8'
  );
  assert.match(footerContent, /Strands Agents \+ Groq API/);
});

test('HeroSection and OperationalDashboard tolerate undefined arrays and nested risk/AI fields without throwing', async () => {
  const motionShimPlugin = {
    name: 'motion-shim-crash-reg',
    setup(build) {
      build.onResolve({ filter: /^motion\/react$/ }, () => ({
        path: 'motion-shim',
        namespace: 'shim',
      }));
      build.onLoad({ filter: /^motion-shim$/, namespace: 'shim' }, () => ({
        contents: `
          import React from 'react';
          export const AnimatePresence = ({ children }) => React.createElement(React.Fragment, null, children);
          export const motion = new Proxy({}, {
            get: (_target, prop) => ({ children, ...rest }) => React.createElement(prop, rest, children)
          });
        `,
        loader: 'js',
      }));
    },
  };

  const tmpHero = path.join(__dirname, `.tmp-hero-${Date.now()}.mjs`);
  const tmpDash = path.join(__dirname, `.tmp-dash-reg-${Date.now()}.mjs`);
  await esbuild.build({
    entryPoints: [path.join(FRONTEND_ROOT, 'src/components/HeroSection.tsx')],
    bundle: true,
    outfile: tmpHero,
    format: 'esm',
    platform: 'node',
    external: ['react', 'react-dom', 'lucide-react'],
    plugins: [motionShimPlugin],
  });
  await esbuild.build({
    entryPoints: [path.join(FRONTEND_ROOT, 'src/components/OperationalDashboard.tsx')],
    bundle: true,
    outfile: tmpDash,
    format: 'esm',
    platform: 'node',
    external: ['react', 'react-dom', 'lucide-react'],
    plugins: [motionShimPlugin],
  });
  const { HeroSection } = await import(pathToFileURL(tmpHero).href);
  const { OperationalDashboard } = await import(pathToFileURL(tmpDash).href);
  await fs.rm(tmpHero, { force: true });
  await fs.rm(tmpDash, { force: true });

  const shipment = createMockShipmentResponse().shipment;
  const heroHtml = renderToStaticMarkup(
    React.createElement(HeroSection, {
      onExplore: () => {},
      onViewDashboard: () => {},
      shipment,
      readings: undefined,
      latestReading: null,
      riskAssessment: {
        ...createMockRiskAssessment(),
        excursions_detected: undefined,
      },
    })
  );
  assert.match(heroHtml, /Temperature Monitoring/);

  const dashHtml = renderToStaticMarkup(
    React.createElement(OperationalDashboard, {
      initialTab: 'ai-insights',
      shipment,
      latestReading: null,
      readings: undefined,
      responseOptions: undefined,
      decisions: undefined,
      hardwareReadings: undefined,
      riskAssessment: {
        ...createMockRiskAssessment(),
        excursions_detected: undefined,
        available_evidence: undefined,
        missing_information: undefined,
        limitations: undefined,
      },
      agentAnalysis: {
        status: 'completed',
        configured: true,
        provider: 'Strands Agents + Groq API',
        model_id: 'openai/gpt-oss-20b',
        replay_id: shipment.active_replay_id,
        evaluated_at: '2026-12-20T10:00:00Z',
        message: 'Completed',
        findings: undefined,
        evidence_retrieved: undefined,
        recommended_options: undefined,
        missing_information: undefined,
        uncertainty_and_limitations: undefined,
        required_setup_steps: undefined,
      },
      selectedOption: null,
      onSelectOption: () => {},
      loading: false,
      replaying: false,
      analyzing: false,
      submittingDecision: false,
      simSubmitting: false,
      simStatus: 'idle',
      simPreset: 'fog_delay',
      simStepIndex: 0,
      errorMessage: null,
      approvalError: null,
      setApprovalError: () => {},
      replayBanner: null,
      latestSavedDecision: null,
      onReplayScenario: async () => null,
      onStartLiveSimulation: async () => {},
      onPauseSimulation: () => {},
      onResumeSimulation: () => {},
      onResetSimulation: async () => {},
      onSubmitManualSimulatedReading: async () => null,
      onSaveBoundaries: async () => true,
      onTriggerAnalysis: async () => {},
      onSubmitApproval: async () => null,
    })
  );
  assert.match(dashHtml, /Frostwatch AI Insights/);
});

test('useFrostwatchDashboard safely handles malformed non-JSON responses and missing arrays', async () => {
  // Case 1: HTML fallback returned instead of JSON (e.g. missing VITE_API_BASE_URL)
  const htmlApiMock = {
    async getShipment() {
      return '<!doctype html><html><body>SPA</body></html>';
    },
    async getReadings() {
      return '<!doctype html><html><body>SPA</body></html>';
    },
    async getRisk() {
      return '<!doctype html><html><body>SPA</body></html>';
    },
    async getDecisions() {
      return '<!doctype html><html><body>SPA</body></html>';
    },
  };

  const { renderHook: renderHtmlHook, effects: htmlEffects } =
    await loadHookWithHarness(htmlApiMock);
  let htmlHook = renderHtmlHook();
  htmlEffects[0].fn();
  await new Promise((resolve) => setTimeout(resolve, 25));
  htmlHook = renderHtmlHook();

  assert.equal(htmlHook.loading, false);
  assert.equal(htmlHook.shipment, null);
  assert.ok(Array.isArray(htmlHook.readings));
  assert.equal(htmlHook.readings.length, 0);
  assert.ok(htmlHook.errorMessage && htmlHook.errorMessage.includes('did not return valid shipment'));

  // Case 2: Valid shipment with undefined arrays in API responses
  const partialApiMock = {
    async getShipment() {
      return {
        ...createMockShipmentResponse(),
        response_options: undefined,
      };
    },
    async getReadings() {
      return { shipment_id: 'FW-001', count: 0, readings: undefined };
    },
    async getRisk() {
      return {
        assessment: {
          ...createMockRiskAssessment(),
          excursions_detected: undefined,
          available_evidence: undefined,
          missing_information: undefined,
          limitations: undefined,
          temperature_trend: undefined,
        },
      };
    },
    async getDecisions() {
      return { shipment_id: 'FW-001', count: 0, decisions: undefined };
    },
  };

  const { renderHook: renderPartialHook, effects: partialEffects } =
    await loadHookWithHarness(partialApiMock);
  let partialHook = renderPartialHook();
  partialEffects[0].fn();
  await new Promise((resolve) => setTimeout(resolve, 25));
  partialHook = renderPartialHook();

  assert.equal(partialHook.errorMessage, null);
  assert.ok(Array.isArray(partialHook.readings));
  assert.ok(Array.isArray(partialHook.responseOptions));
  assert.ok(Array.isArray(partialHook.decisions));
  assert.ok(Array.isArray(partialHook.riskAssessment?.excursions_detected));
  assert.equal(partialHook.riskAssessment?.temperature_trend?.direction, 'insufficient_data');
});

test('apiClient resolves API Gateway URL in production, prevents Amplify fallback, avoids /api/v1 duplication, and preserves local dev', async () => {
  // 1. Test bundle built WITH production VITE_API_BASE_URL
  const prodConfiguredFile = path.join(__dirname, `.tmp-api-prod-${Date.now()}.mjs`);
  await esbuild.build({
    entryPoints: [path.join(FRONTEND_ROOT, 'src/services/apiClient.ts')],
    bundle: true,
    outfile: prodConfiguredFile,
    format: 'esm',
    platform: 'node',
    packages: 'external',
    define: {
      'import.meta.env.PROD': 'true',
      'import.meta.env.VITE_API_BASE_URL': JSON.stringify(
        'https://w41p7mnde5.execute-api.ap-south-2.amazonaws.com'
      ),
    },
  });

  let prodMod;
  try {
    prodMod = await import(pathToFileURL(prodConfiguredFile).href);
  } finally {
    await fs.rm(prodConfiguredFile, { force: true });
  }

  assert.equal(
    prodMod.apiConfig.baseURL,
    'https://w41p7mnde5.execute-api.ap-south-2.amazonaws.com/api/v1'
  );
  assert.equal(prodMod.apiConfig.configError, null);

  // Verify resolveApiConfig normalizes trailing slashes & avoids /api/v1 duplication
  assert.deepEqual(
    prodMod.resolveApiConfig({
      viteApiBaseUrl: 'https://w41p7mnde5.execute-api.ap-south-2.amazonaws.com/',
      isProd: true,
    }),
    {
      baseURL: 'https://w41p7mnde5.execute-api.ap-south-2.amazonaws.com/api/v1',
      configError: null,
    }
  );
  assert.deepEqual(
    prodMod.resolveApiConfig({
      viteApiBaseUrl: 'https://w41p7mnde5.execute-api.ap-south-2.amazonaws.com/api/v1/',
      isProd: true,
    }),
    {
      baseURL: 'https://w41p7mnde5.execute-api.ap-south-2.amazonaws.com/api/v1',
      configError: null,
    }
  );

  // Missing production env var -> clear error and baseURL null (never /api/v1 or window.location.origin)
  const missingProd = prodMod.resolveApiConfig({ viteApiBaseUrl: '', isProd: true });
  assert.equal(missingProd.baseURL, null);
  assert.match(missingProd.configError ?? '', /VITE_API_BASE_URL is missing/);

  // Amplify origin in production -> rejected cleanly
  const amplifyProd = prodMod.resolveApiConfig({
    viteApiBaseUrl: 'https://frostwatch.amplify.app/api/v1',
    isProd: true,
    currentOrigin: 'https://frostwatch.amplify.app',
  });
  assert.equal(amplifyProd.baseURL, null);
  assert.match(amplifyProd.configError ?? '', /Amplify hosting origin/);

  // Local dev continues to use local proxy '/api/v1' or explicit local backend URL
  assert.deepEqual(prodMod.resolveApiConfig({ viteApiBaseUrl: '', isProd: false }), {
    baseURL: '/api/v1',
    configError: null,
  });
  assert.deepEqual(
    prodMod.resolveApiConfig({ viteApiBaseUrl: 'http://127.0.0.1:8000', isProd: false }),
    {
      baseURL: 'http://127.0.0.1:8000/api/v1',
      configError: null,
    }
  );

  // Remove dead adapter block below and verify via customAxiosShim capture
  const _noop = 0;
  const customAxiosShim = {
    name: 'axios-capture',
    setup(build) {
      build.onResolve({ filter: /^axios$/ }, () => ({
        path: 'axios-capture',
        namespace: 'shim',
      }));
      build.onLoad({ filter: /^axios-capture$/, namespace: 'shim' }, () => ({
        contents: `
          export default {
            create(cfg) {
              const interceptors = [];
              return {
                interceptors: { request: { use: (fn) => interceptors.push(fn) } },
                async get(url, opts) {
                  let reqCfg = { baseURL: cfg.baseURL, url, ...(opts || {}) };
                  for (const fn of interceptors) reqCfg = await fn(reqCfg);
                  const resolved = (reqCfg.baseURL || '') + url;
                  globalThis.__FW_CAPTURE_URLS__.push(resolved);
                  return { data: { shipment: { shipment_id: 'FW-001' }, latest_reading: null, readings_count: 0, configured_boundaries: {}, response_options: [] } };
                },
                async post(url, body, opts) { return this.get(url, opts); },
                async patch(url, body, opts) { return this.get(url, opts); }
              };
            },
            isAxiosError: () => false
          };
        `,
        loader: 'js',
      }));
    },
  };

  globalThis.__FW_CAPTURE_URLS__ = [];
  const captureProdFile = path.join(__dirname, `.tmp-api-cap-${Date.now()}.mjs`);
  await esbuild.build({
    entryPoints: [path.join(FRONTEND_ROOT, 'src/services/apiClient.ts')],
    bundle: true,
    outfile: captureProdFile,
    format: 'esm',
    platform: 'node',
    plugins: [customAxiosShim],
    define: {
      'import.meta.env.PROD': 'true',
      'import.meta.env.VITE_API_BASE_URL': JSON.stringify(
        'https://w41p7mnde5.execute-api.ap-south-2.amazonaws.com/'
      ),
    },
  });
  const capProd = await import(pathToFileURL(captureProdFile).href);
  await fs.rm(captureProdFile, { force: true });
  await capProd.frostwatchApi.getShipment('FW-001');
  assert.equal(globalThis.__FW_CAPTURE_URLS__.length, 1);
  assert.equal(
    globalThis.__FW_CAPTURE_URLS__[0],
    'https://w41p7mnde5.execute-api.ap-south-2.amazonaws.com/api/v1/shipments/FW-001'
  );
  assert.equal(
    globalThis.__FW_CAPTURE_URLS__.some((u) => u.includes('frostwatch.amplify.app')),
    false
  );

  // Missing env in prod -> rejects cleanly without calling transport
  globalThis.__FW_CAPTURE_URLS__ = [];
  const captureMissingFile = path.join(__dirname, `.tmp-api-miss-${Date.now()}.mjs`);
  await esbuild.build({
    entryPoints: [path.join(FRONTEND_ROOT, 'src/services/apiClient.ts')],
    bundle: true,
    outfile: captureMissingFile,
    format: 'esm',
    platform: 'node',
    plugins: [customAxiosShim],
    define: {
      'import.meta.env.PROD': 'true',
      'import.meta.env.VITE_API_BASE_URL': '""',
    },
  });
  const capMissing = await import(pathToFileURL(captureMissingFile).href);
  await fs.rm(captureMissingFile, { force: true });
  await assert.rejects(
    () => capMissing.frostwatchApi.getShipment('FW-001'),
    /VITE_API_BASE_URL is missing/
  );
  assert.equal(globalThis.__FW_CAPTURE_URLS__.length, 0);
  delete globalThis.__FW_CAPTURE_URLS__;
});
