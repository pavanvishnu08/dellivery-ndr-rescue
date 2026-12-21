import { apiGet } from "./api";
import type { HealthResponse } from "../types/health";

export async function fetchBackendHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return apiGet<HealthResponse>("/health", signal);
}
