export type DataSourceMode = 'SIMULATED' | 'HARDWARE';

export type SimulationPreset =
  | 'fog_delay'
  | 'freeze_risk'
  | 'normal'
  | 'warning'
  | 'lower_excursion'
  | 'upper_excursion'
  | 'interactive';

export type ResponseOptionCode =
  | 'WAIT_FOR_VAN'
  | 'DIVERT_TO_ALTERNATIVE_CLINIC'
  | 'SEND_BACKUP_EQUIPMENT';

export type RiskState =
  | 'Within configured range'
  | 'Approaching lower boundary'
  | 'At lower boundary'
  | 'Lower boundary excursion'
  | 'Approaching upper boundary'
  | 'At upper boundary'
  | 'Upper boundary excursion'
  | 'Insufficient monitoring data';

export type TrendDirection = 'cooling' | 'warming' | 'stable' | 'insufficient_data';

export interface Shipment {
  shipment_id: string;
  vaccine_type: string;
  min_temp: number;
  max_temp: number;
  status: string;
  eta: string;
  destination: string;
  created_at: string;
  active_replay_id: string | null;
  delay_minutes: number;
  is_simulated: boolean;
  storage_range_note: string;
}

export interface Reading {
  reading_id: string;
  shipment_id: string;
  replay_id: string;
  timestamp: string;
  elapsed_minutes: number;
  temp_c: number;
  ambient_c: number;
  reading_source: string;
  sensor_id?: string | null;
}

export interface HardwareStatus {
  connected: boolean;
  status_label: 'CONNECTED' | 'STALE' | 'DISCONNECTED';
  sensor_id: string | null;
  shipment_id: string;
  reading_source: string;
  last_reading_at: string | null;
  freshness_minutes: number | null;
  latest_temp_c: number | null;
  message: string;
}

export interface ResponseOption {
  option_code: ResponseOptionCode;
  title: string;
  estimated_response_time: string;
  required_resources: string[];
  operational_assumptions: string[];
  potential_risks: string[];
  explanation: string;
  is_illustrative_estimate: boolean;
  estimate_disclaimer: string;
}

export interface ShipmentDetailResponse {
  shipment: Shipment;
  latest_reading: Reading | null;
  readings_count: number;
  configured_boundaries: {
    min_temp_c: number;
    max_temp_c: number;
    note: string;
  };
  response_options: ResponseOption[];
  hardware_status?: HardwareStatus | null;
}

export interface ReadingsListResponse {
  shipment_id: string;
  replay_id: string | null;
  is_simulated: boolean;
  order: 'asc' | 'desc';
  count: number;
  readings: Reading[];
}

export interface ExcursionEvent {
  reading_id: string;
  timestamp: string;
  temp_c: number;
  boundary_type: 'lower' | 'upper';
  configured_limit_c: number;
  breach_magnitude_c: number;
}

export interface TemperatureTrend {
  direction: TrendDirection;
  rate_c_per_minute: number | null;
  rate_c_per_hour: number | null;
  delta_c: number | null;
  observation_window_minutes: number | null;
  sample_count: number;
}

export interface RiskAssessment {
  shipment_id: string;
  replay_id: string | null;
  evaluated_at: string;
  risk_state: RiskState;
  configured_min_c: number;
  configured_max_c: number;
  current_temp_c: number | null;
  latest_reading_at: string | null;
  reading_age_minutes: number | null;
  is_stale: boolean;
  reading_count: number;
  distance_to_min_c: number | null;
  distance_to_max_c: number | null;
  temperature_trend: TemperatureTrend;
  excursions_detected: ExcursionEvent[];
  has_historical_excursion: boolean;
  gap_count: number;
  available_evidence: string[];
  missing_information: string[];
  limitations: string[];
}

export interface RiskEvaluationResponse {
  assessment: RiskAssessment;
}

export interface SimulateRiskResponse {
  is_simulated: boolean;
  reading_source: string;
  assessment: RiskAssessment;
}

export interface AgentAnalysisResult {
  shipment_id: string;
  replay_id: string | null;
  status: 'not_configured' | 'completed' | 'error';
  analysis_status?: string;
  configured: boolean;
  provider: string;
  model_id: string | null;
  evaluated_at: string;
  created_at?: string;
  message: string;
  executive_summary?: string | null;
  recorded_facts?: string[];
  risk_findings?: string[];
  ai_interpretation?: string | null;
  possible_next_steps?: string[];
  missing_information?: string[];
  safety_notice?: string;
  tools_called?: string[];
  findings: string[];
  evidence_retrieved: string[];
  temperature_trend_explanation: string | null;
  delay_analysis: string | null;
  operational_considerations: string[];
  recommended_options: string[];
  uncertainty_and_limitations: string[];
  required_setup_steps: string[];
}

export interface AnalyzeShipmentResponse {
  analysis: AgentAnalysisResult;
}

export interface Decision {
  decision_id: string;
  shipment_id: string;
  replay_id: string;
  selected_option: ResponseOptionCode;
  approved_by: string;
  approved_at: string;
  decision_status: string;
  risk_snapshot: Record<string, unknown>;
  notes: string | null;
}

export interface DecisionResponse {
  message: string;
  decision: Decision;
}

export interface DecisionHistoryResponse {
  shipment_id: string;
  count: number;
  decisions: Decision[];
}

export interface StartScenarioResponse {
  message: string;
  replay_id: string;
  is_simulated: boolean;
  reading_source: string;
  readings_generated: number;
  shipment: Shipment;
}

export interface SimulatedReadingCreateResponse {
  message: string;
  reading: Reading;
  shipment: Shipment;
  assessment: RiskAssessment;
}
