/**
 * Typed Mock API Layer for MicroInsight
 * Returns strictly typed shapes matching OpenAPI schema.
 * All responses represent Sample Data and must be displayed with the SampleDataBadge.
 */
import {
  ServiceListResponse,
  ServiceDetail,
  ServiceTopologyResponse,
  AnomalyListResponse,
  IncidentListResponse,
  IncidentDetailResponse,
  OverviewSeriesResponse,
} from "@/types/api";
import {
  MOCK_SERVICES,
  MOCK_SERVICE_DETAILS,
  MOCK_TOPOLOGY_RESPONSE,
  MOCK_ANOMALIES,
  MOCK_INCIDENTS_LIST,
  MOCK_INCIDENT_HIGH_CONFIDENCE,
  MOCK_INCIDENT_MODERATE_CONFIDENCE,
  MOCK_INCIDENT_LOW_CONFIDENCE,
  generateOverviewSeries,
} from "./mock-data";

const SIMULATED_LATENCY_MS = 60;

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

export const mockApi = {
  /** List all monitored microservices */
  async getServices(): Promise<ServiceListResponse> {
    await sleep(SIMULATED_LATENCY_MS);
    return {
      services: MOCK_SERVICES,
      total: MOCK_SERVICES.length,
    };
  },

  /** Get specific service details by ID */
  async getServiceDetail(serviceId: string): Promise<ServiceDetail | null> {
    await sleep(SIMULATED_LATENCY_MS);
    return MOCK_SERVICE_DETAILS[serviceId] || null;
  },

  /** Get 5-service topology graph with runtime metrics */
  async getServiceTopology(): Promise<ServiceTopologyResponse> {
    await sleep(SIMULATED_LATENCY_MS);
    return MOCK_TOPOLOGY_RESPONSE;
  },

  /** List detected statistical anomalies */
  async getAnomalies(): Promise<AnomalyListResponse> {
    await sleep(SIMULATED_LATENCY_MS);
    return {
      anomalies: MOCK_ANOMALIES,
      total: MOCK_ANOMALIES.length,
    };
  },

  /** List incidents across confidence tiers */
  async getIncidents(): Promise<IncidentListResponse> {
    await sleep(SIMULATED_LATENCY_MS);
    return {
      incidents: MOCK_INCIDENTS_LIST,
      total: MOCK_INCIDENTS_LIST.length,
    };
  },

  /** Get detailed incident diagnosis with multi-tiered evidence */
  async getIncidentDetail(incidentId: string): Promise<IncidentDetailResponse | null> {
    await sleep(SIMULATED_LATENCY_MS);
    if (incidentId === "inc-2026-001") return MOCK_INCIDENT_HIGH_CONFIDENCE;
    if (incidentId === "inc-2026-002") return MOCK_INCIDENT_MODERATE_CONFIDENCE;
    if (incidentId === "inc-2026-003") return MOCK_INCIDENT_LOW_CONFIDENCE;
    return MOCK_INCIDENT_HIGH_CONFIDENCE;
  },

  /** Get time-series aggregated metrics for overview dashboard */
  async getOverviewSeries(timeRange = "1h"): Promise<OverviewSeriesResponse> {
    await sleep(SIMULATED_LATENCY_MS);
    return generateOverviewSeries(60);
  },
};
