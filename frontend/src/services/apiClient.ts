import axios, { AxiosError } from 'axios';
import {
  AnalyzeShipmentResponse,
  DataSourceMode,
  DecisionHistoryResponse,
  DecisionResponse,
  ReadingsListResponse,
  ResponseOptionCode,
  RiskEvaluationResponse,
  ShipmentDetailResponse,
  SimulateRiskResponse,
  SimulatedReadingCreateResponse,
  SimulationPreset,
  StartScenarioResponse,
} from '../types/frostwatch';

const baseURL = import.meta.env.VITE_API_BASE_URL || '/api/v1';

const http = axios.create({
  baseURL,
  timeout: 15000,
  headers: {
    'Content-Type': 'application/json',
  },
});

export function extractApiErrorMessage(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const axiosErr = error as AxiosError<{ detail?: string; message?: string }>;
    if (axiosErr.response?.data?.detail) {
      return axiosErr.response.data.detail;
    }
    if (axiosErr.response?.data?.message) {
      return axiosErr.response.data.message;
    }
    if (axiosErr.message) {
      return axiosErr.message;
    }
  }
  if (error instanceof Error) {
    return error.message;
  }
  return 'An unexpected communication error occurred.';
}

export const frostwatchApi = {
  async startScenario(payload?: {
    min_temp_c?: number;
    max_temp_c?: number;
    preset?: SimulationPreset;
  }): Promise<StartScenarioResponse> {
    const { data } = await http.post<StartScenarioResponse>(
      '/scenario/start',
      payload ?? {}
    );
    return data;
  },

  async simulateRisk(payload: {
    temp_c: number;
    min_temp_c?: number;
    max_temp_c?: number;
    shipment_id?: string;
  }): Promise<SimulateRiskResponse> {
    const { data } = await http.post<SimulateRiskResponse>(
      '/scenario/simulate-risk',
      payload
    );
    return data;
  },

  async ingestSimulatedReading(
    shipmentId: string,
    payload: {
      temp_c: number;
      ambient_c?: number;
      min_temp_c?: number;
      max_temp_c?: number;
      sensor_id?: string;
    }
  ): Promise<SimulatedReadingCreateResponse> {
    const { data } = await http.post<SimulatedReadingCreateResponse>(
      `/shipments/${shipmentId}/readings/simulated`,
      payload
    );
    return data;
  },

  async updateBoundaries(
    shipmentId: string,
    payload: { min_temp_c: number; max_temp_c: number }
  ): Promise<ShipmentDetailResponse> {
    const { data } = await http.patch<ShipmentDetailResponse>(
      `/shipments/${shipmentId}/boundaries`,
      payload
    );
    return data;
  },

  async getShipment(shipmentId: string): Promise<ShipmentDetailResponse> {
    const { data } = await http.get<ShipmentDetailResponse>(`/shipments/${shipmentId}`);
    return data;
  },

  async getReadings(
    shipmentId: string,
    order: 'asc' | 'desc' = 'asc',
    source?: DataSourceMode
  ): Promise<ReadingsListResponse> {
    const { data } = await http.get<ReadingsListResponse>(
      `/shipments/${shipmentId}/readings`,
      { params: source ? { order, source } : { order } }
    );
    return data;
  },

  async getRisk(
    shipmentId: string,
    source?: DataSourceMode
  ): Promise<RiskEvaluationResponse> {
    const { data } = await http.get<RiskEvaluationResponse>(
      `/shipments/${shipmentId}/risk`,
      { params: source ? { source } : undefined }
    );
    return data;
  },

  async analyzeShipment(
    shipmentId: string,
    workerQuestion?: string
  ): Promise<AnalyzeShipmentResponse> {
    // Returns HTTP 200 on success, or 422/503 with structured AgentAnalysisResult on error/disabled.
    const response = await http.post<AnalyzeShipmentResponse>(
      `/shipments/${shipmentId}/analyze`,
      workerQuestion ? { worker_question: workerQuestion } : {},
      {
        timeout: 90000,
        validateStatus: (status) =>
          (status >= 200 && status < 300) ||
          status === 422 ||
          status === 501 ||
          status === 503,
      }
    );
    return response.data;
  },

  async approveDecision(
    shipmentId: string,
    payload: {
      replay_id: string;
      selected_option: ResponseOptionCode;
      approved_by: string;
      notes?: string;
    }
  ): Promise<DecisionResponse> {
    const { data } = await http.post<DecisionResponse>(
      `/shipments/${shipmentId}/approve`,
      payload
    );
    return data;
  },

  async getDecisions(shipmentId: string): Promise<DecisionHistoryResponse> {
    const { data } = await http.get<DecisionHistoryResponse>(
      `/shipments/${shipmentId}/decisions`
    );
    return data;
  },
};
