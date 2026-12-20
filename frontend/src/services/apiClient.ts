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

export interface ApiConfigResolution {
  baseURL: string | null;
  configError: string | null;
}

export function resolveApiConfig(options?: {
  viteApiBaseUrl?: string;
  isProd?: boolean;
  currentOrigin?: string;
}): ApiConfigResolution {
  const isProd = options?.isProd ?? Boolean(import.meta.env?.PROD);
  const currentOrigin =
    options?.currentOrigin ??
    (typeof window !== 'undefined' ? window.location?.origin : undefined);

  const trimmed = (options?.viteApiBaseUrl ?? '').trim().replace(/\/+$/, '');

  if (!trimmed) {
    if (isProd) {
      return {
        baseURL: null,
        configError:
          'Frontend configuration error: VITE_API_BASE_URL is missing in this production build. Set VITE_API_BASE_URL to your AWS API Gateway base URL in Amplify Hosting environment variables and redeploy.',
      };
    }
    // Local Vite dev server proxies /api -> http://127.0.0.1:8000 (see vite.config.ts)
    return { baseURL: '/api/v1', configError: null };
  }

  let parsed: URL;
  try {
    parsed = new URL(trimmed);
  } catch {
    if (!isProd && trimmed.startsWith('/')) {
      const normalizedRel = trimmed.replace(/(\/api\/v1)+$/i, '');
      return {
        baseURL: normalizedRel ? `${normalizedRel}/api/v1` : '/api/v1',
        configError: null,
      };
    }
    return {
      baseURL: null,
      configError: `Frontend configuration error: VITE_API_BASE_URL ("${trimmed}") must be a valid http or https URL.`,
    };
  }

  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
    return {
      baseURL: null,
      configError: `Frontend configuration error: VITE_API_BASE_URL must use http or https (got "${parsed.protocol}").`,
    };
  }

  const lowerHost = parsed.hostname.toLowerCase();
  if (
    isProd &&
    (lowerHost.endsWith('.amplify.app') ||
      lowerHost.endsWith('.amplifyapp.com') ||
      (currentOrigin !== undefined && parsed.origin === currentOrigin))
  ) {
    return {
      baseURL: null,
      configError: `Frontend configuration error: VITE_API_BASE_URL ("${parsed.origin}") cannot point to the frontend Amplify hosting origin. Set VITE_API_BASE_URL to the backend API Gateway URL.`,
    };
  }

  const cleanPath = parsed.pathname
    .replace(/\/+$/, '')
    .replace(/(\/api\/v1)+$/i, '');
  return {
    baseURL: `${parsed.origin}${cleanPath}/api/v1`,
    configError: null,
  };
}

export const apiConfig = resolveApiConfig({
  viteApiBaseUrl: import.meta.env?.VITE_API_BASE_URL,
  isProd: Boolean(import.meta.env?.PROD),
});

const http = axios.create({
  baseURL: apiConfig.baseURL ?? undefined,
  timeout: 15000,
  headers: {
    'Content-Type': 'application/json',
  },
});

http.interceptors.request.use((config) => {
  if (apiConfig.configError || !apiConfig.baseURL) {
    return Promise.reject(
      new Error(
        apiConfig.configError ??
          'Frontend configuration error: API base URL is not configured.'
      )
    );
  }
  return config;
});

function assertJsonObject<T>(data: unknown, endpoint: string): T {
  if (!data || typeof data !== 'object' || Array.isArray(data)) {
    throw new Error(
      `Invalid response from ${endpoint}: expected JSON object. Check VITE_API_BASE_URL configuration.`
    );
  }
  return data as T;
}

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
    ambient_temp_c?: number;
    delay_minutes?: number;
    vary_ambient?: boolean;
  }): Promise<StartScenarioResponse> {
    const { data } = await http.post<StartScenarioResponse>(
      '/scenario/start',
      payload ?? {}
    );
    return assertJsonObject<StartScenarioResponse>(data, '/scenario/start');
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
    return assertJsonObject<SimulateRiskResponse>(
      data,
      '/scenario/simulate-risk'
    );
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
    return assertJsonObject<SimulatedReadingCreateResponse>(
      data,
      `/shipments/${shipmentId}/readings/simulated`
    );
  },

  async updateBoundaries(
    shipmentId: string,
    payload: { min_temp_c: number; max_temp_c: number }
  ): Promise<ShipmentDetailResponse> {
    const { data } = await http.patch<ShipmentDetailResponse>(
      `/shipments/${shipmentId}/boundaries`,
      payload
    );
    return assertJsonObject<ShipmentDetailResponse>(
      data,
      `/shipments/${shipmentId}/boundaries`
    );
  },

  async getShipment(shipmentId: string): Promise<ShipmentDetailResponse> {
    const { data } = await http.get<ShipmentDetailResponse>(
      `/shipments/${shipmentId}`,
      { params: { _t: Date.now() } }
    );
    return assertJsonObject<ShipmentDetailResponse>(data, `/shipments/${shipmentId}`);
  },

  async getReadings(
    shipmentId: string,
    order: 'asc' | 'desc' = 'asc',
    source?: DataSourceMode
  ): Promise<ReadingsListResponse> {
    const { data } = await http.get<ReadingsListResponse>(
      `/shipments/${shipmentId}/readings`,
      { params: source ? { order, source, _t: Date.now() } : { order, _t: Date.now() } }
    );
    return assertJsonObject<ReadingsListResponse>(
      data,
      `/shipments/${shipmentId}/readings`
    );
  },

  async getRisk(
    shipmentId: string,
    source?: DataSourceMode
  ): Promise<RiskEvaluationResponse> {
    const { data } = await http.get<RiskEvaluationResponse>(
      `/shipments/${shipmentId}/risk`,
      { params: source ? { source, _t: Date.now() } : { _t: Date.now() } }
    );
    return assertJsonObject<RiskEvaluationResponse>(
      data,
      `/shipments/${shipmentId}/risk`
    );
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
    return assertJsonObject<AnalyzeShipmentResponse>(
      response.data,
      `/shipments/${shipmentId}/analyze`
    );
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
    return assertJsonObject<DecisionResponse>(
      data,
      `/shipments/${shipmentId}/approve`
    );
  },

  async getDecisions(shipmentId: string): Promise<DecisionHistoryResponse> {
    const { data } = await http.get<DecisionHistoryResponse>(
      `/shipments/${shipmentId}/decisions`,
      { params: { _t: Date.now() } }
    );
    return assertJsonObject<DecisionHistoryResponse>(
      data,
      `/shipments/${shipmentId}/decisions`
    );
  },
};
