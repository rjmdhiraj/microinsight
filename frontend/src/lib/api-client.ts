/**
 * MicroInsight API Client
 * 
 * Guarantees:
 * 1. Same-origin API calls routed via Next.js rewrites (/api/... -> http://backend:8000/api/...).
 * 2. Session authentication uses httpOnly, Secure, SameSite=Lax cookie automatically handled by browser.
 * 3. Double-submit CSRF protection: reads 'csrf_token' cookie from document.cookie and sends 'x-csrf-token' header on mutating methods.
 * 4. Zero sensitive data (passwords, session tokens, API keys) stored in localStorage or sessionStorage.
 */

import {
  RegisterRequest,
  RegisterResponse,
  VerifyEmailRequest,
  LoginRequest,
  LoginResponse,
  PasswordResetRequest,
  PasswordResetConfirmRequest,
  UserMeResponse,
  ApiKeyListResponse,
  CreateApiKeyResponse,
  IncidentItem,
  IncidentListResponse,
  IncidentDetailResponse,
  IncidentStatusUpdateRequest,
  IncidentAssignRequest,
  IncidentTimelineResponse,
  ServiceTopologyResponse,
  OverviewSeriesResponse,
  ServiceListResponse,
  ServiceDetail,
  OrgMemberListResponse,
  OrgDetailResponse,
  InviteListResponse,
  InviteItem,
  IngestionCheckResponse,
  LogListResponse,
  TraceDetailResponse,
  MetricListResponse,
} from "../types/api";

export class ApiError extends Error {
  public status: number;
  public detail: string;

  constructor(status: number, detail: string) {
    super(`API Error ${status}: ${detail}`);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

/**
 * Extracts a cookie value by name from document.cookie in browser environments.
 */
export function getCookie(name: string): string | null {
  if (typeof document === "undefined") {
    return null;
  }
  const match = document.cookie.match(new RegExp("(^|;\\s*)(" + name + ")=([^;]*)"));
  return match ? decodeURIComponent(match[3]) : null;
}

/**
 * Retrieves the current readable CSRF token.
 */
export function getCsrfToken(): string | null {
  return getCookie("csrf_token");
}

export interface RequestOptions extends RequestInit {
  params?: Record<string, string | number | boolean | undefined>;
}

/**
 * Dispatches same-origin HTTP request to backend via Next.js rewrites.
 */
export async function apiRequest<T>(endpoint: string, options: RequestOptions = {}): Promise<T> {
  const { params, headers: customHeaders, ...fetchOptions } = options;
  const method = (fetchOptions.method || "GET").toUpperCase();

  let url = endpoint.startsWith("/") ? endpoint : `/${endpoint}`;
  if (!url.startsWith("/api/")) {
    url = `/api/v1${url}`;
  }

  if (params) {
    const query = new URLSearchParams();
    for (const [k, v] of Object.entries(params)) {
      if (v !== undefined) {
        query.set(k, String(v));
      }
    }
    const qs = query.toString();
    if (qs) {
      url += (url.includes("?") ? "&" : "?") + qs;
    }
  }

  const headers = new Headers(customHeaders);
  headers.set("Accept", "application/json");

  // Mutating requests require Content-Type and CSRF double-submit token
  if (["POST", "PUT", "PATCH", "DELETE"].includes(method)) {
    if (!headers.has("Content-Type") && fetchOptions.body) {
      headers.set("Content-Type", "application/json");
    }
    const csrfToken = getCsrfToken();
    if (csrfToken) {
      headers.set("x-csrf-token", csrfToken);
    }
  }

  const res = await fetch(url, {
    ...fetchOptions,
    method,
    headers,
    credentials: "same-origin", // Browser attaches httpOnly session_token cookie automatically
  });

  if (!res.ok) {
    let detail = `Request failed with status ${res.status}`;
    try {
      const errJson = await res.json();
      detail = errJson.detail || errJson.message || JSON.stringify(errJson);
    } catch {
      try {
        const text = await res.text();
        if (text) detail = text;
      } catch {
        // use default detail
      }
    }
    throw new ApiError(res.status, detail);
  }

  if (res.status === 204) {
    return {} as T;
  }

  return (await res.json()) as T;
}

// ============================================================================
// Strongly-Typed API Namespace Methods
// ============================================================================

export const api = {
  // Authentication & Session
  auth: {
    signup: (data: RegisterRequest) =>
      apiRequest<RegisterResponse>("/auth/register", {
        method: "POST",
        body: JSON.stringify(data),
      }),
    verifyEmail: (data: VerifyEmailRequest) =>
      apiRequest<{ status: string; message: string }>("/auth/verify-email", {
        method: "POST",
        body: JSON.stringify(data),
      }),
    login: (data: LoginRequest) =>
      apiRequest<LoginResponse>("/auth/login", {
        method: "POST",
        body: JSON.stringify(data),
      }),
    logout: () =>
      apiRequest<{ status: string }>("/auth/logout", {
        method: "POST",
      }),
    getMe: () =>
      apiRequest<UserMeResponse>("/auth/me", {
        method: "GET",
      }),
    forgotPassword: (data: PasswordResetRequest) =>
      apiRequest<{ status: string; message: string }>("/auth/password-reset-request", {
        method: "POST",
        body: JSON.stringify(data),
      }),
    resetPassword: (data: PasswordResetConfirmRequest) =>
      apiRequest<{ status: string; message: string }>("/auth/password-reset-confirm", {
        method: "POST",
        body: JSON.stringify(data),
      }),
    acceptInvite: (token: string) =>
      apiRequest<{ status: string; message: string }>(`/orgs/invites/${encodeURIComponent(token)}/accept`, {
        method: "POST",
      }),
  },

  // Ingestion API Keys (Owner-only mutation)
  apikeys: {
    list: () =>
      apiRequest<ApiKeyListResponse>("/api-keys", {
        method: "GET",
      }),
    create: (name: string) =>
      apiRequest<CreateApiKeyResponse>("/api-keys", {
        method: "POST",
        body: JSON.stringify({ name }),
      }),
    revoke: (id: string) =>
      apiRequest<{ status: string; message: string }>(`/api-keys/${encodeURIComponent(id)}`, {
        method: "DELETE",
      }),
  },

  // Incidents & RCA
  incidents: {
    list: (params?: { status?: string; severity?: string; limit?: number; offset?: number }) =>
      apiRequest<IncidentListResponse>("/incidents", {
        method: "GET",
        params,
      }),
    get: (id: string) =>
      apiRequest<IncidentDetailResponse>(`/incidents/${id}`, {
        method: "GET",
      }),
    updateStatus: (id: string, data: IncidentStatusUpdateRequest) =>
      apiRequest<IncidentItem>(`/incidents/${id}/status`, {
        method: "PATCH",
        body: JSON.stringify(data),
      }),
    assign: (id: string, data: IncidentAssignRequest) =>
      apiRequest<IncidentItem>(`/incidents/${id}/assign`, {
        method: "PATCH",
        body: JSON.stringify(data),
      }),
    timeline: (id: string) =>
      apiRequest<IncidentTimelineResponse>(`/incidents/${id}/timeline`, {
        method: "GET",
      }),
  },

  // Organizations & Members
  orgs: {
    getCurrent: () =>
      apiRequest<OrgDetailResponse>("/orgs/current", {
        method: "GET",
      }),
    updateCurrent: (data: { name?: string; slug?: string }) =>
      apiRequest<OrgDetailResponse>("/orgs/current", {
        method: "PATCH",
        body: JSON.stringify(data),
      }),
    listMembers: () =>
      apiRequest<OrgMemberListResponse>("/orgs/members", {
        method: "GET",
      }),
    removeMember: (userId: string) =>
      apiRequest<{ status: string; message: string }>(`/orgs/members/${userId}`, {
        method: "DELETE",
      }),
    listInvites: () =>
      apiRequest<InviteListResponse>("/orgs/invites", {
        method: "GET",
      }),
    createInvite: (data: { email: string; role: string }) =>
      apiRequest<InviteItem>("/orgs/invites", {
        method: "POST",
        body: JSON.stringify(data),
      }),
    revokeInvite: (inviteId: string) =>
      apiRequest<{ status: string; message: string }>(`/orgs/invites/${inviteId}`, {
        method: "DELETE",
      }),
  },

  // Onboarding
  onboarding: {
    checkIngestion: (keyId?: string) =>
      apiRequest<IngestionCheckResponse>(
        `/onboarding/ingestion-check${keyId ? `?key_id=${encodeURIComponent(keyId)}` : ""}`,
        {
          method: "GET",
        }
      ),
  },

  // Topology & Services
  services: {
    list: (params?: { limit?: number; offset?: number }) =>
      apiRequest<ServiceListResponse>("/services", {
        method: "GET",
        params,
      }),
    get: (id: string) =>
      apiRequest<ServiceDetail>(`/services/${id}`, {
        method: "GET",
      }),
    topology: (windowSeconds: number = 900) =>
      apiRequest<ServiceTopologyResponse>("/services/topology", {
        method: "GET",
        params: { window_seconds: windowSeconds },
      }),
  },

  // System Overview Telemetry
  overview: {
    getSeries: (timeRange: string = "1h", stepSeconds?: number) =>
      apiRequest<OverviewSeriesResponse>("/overview/series", {
        method: "GET",
        params: { time_range: timeRange, step_seconds: stepSeconds },
      }),
  },

  // Real Telemetry Explorers (Logs, Traces, Metrics)
  telemetry: {
    getLogs: (params?: {
      service?: string;
      severity?: string;
      time_range?: string;
      start_time?: string;
      end_time?: string;
      query?: string;
      trace_id?: string;
      cursor?: string;
      limit?: number;
    }) =>
      apiRequest<LogListResponse>("/telemetry/logs", {
        method: "GET",
        params,
      }),
    getTrace: (traceId: string, params?: { time_range?: string; start_time?: string; end_time?: string }) =>
      apiRequest<TraceDetailResponse>(`/telemetry/spans/${encodeURIComponent(traceId)}`, {
        method: "GET",
        params,
      }),
    getMetrics: (params?: {
      service?: string;
      metric_name?: string;
      time_range?: string;
      start_time?: string;
      end_time?: string;
      step_seconds?: number;
    }) =>
      apiRequest<MetricListResponse>("/telemetry/metrics", {
        method: "GET",
        params,
      }),
  },
};
