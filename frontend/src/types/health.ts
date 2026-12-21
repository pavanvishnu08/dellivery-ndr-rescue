export type DatabaseStatus = "not_configured" | "connected" | "unreachable";

export interface HealthResponse {
  status: "ok" | "degraded";
  service: string;
  version: string;
  environment: string;
  database: DatabaseStatus;
  timestamp: string;
}

export interface HealthCheckState {
  data: HealthResponse | null;
  error: string | null;
  loading: boolean;
  latencyMs: number | null;
  lastCheckedAt: string | null;
}
