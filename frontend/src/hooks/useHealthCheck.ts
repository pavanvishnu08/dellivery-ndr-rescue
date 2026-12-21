import { useCallback, useEffect, useState } from "react";
import { fetchBackendHealth } from "../services/healthService";
import type { HealthCheckState } from "../types/health";

const INITIAL_STATE: HealthCheckState = {
  data: null,
  error: null,
  loading: true,
  latencyMs: null,
  lastCheckedAt: null,
};

export function useHealthCheck(): HealthCheckState & { refresh: () => void } {
  const [state, setState] = useState<HealthCheckState>(INITIAL_STATE);

  const runCheck = useCallback(async (signal?: AbortSignal) => {
    setState((prev) => ({ ...prev, loading: true, error: null }));
    const started = performance.now();
    try {
      const data = await fetchBackendHealth(signal);
      const latencyMs = Math.round(performance.now() - started);
      setState({
        data,
        error: null,
        loading: false,
        latencyMs,
        lastCheckedAt: new Date().toISOString(),
      });
    } catch (err) {
      if (signal?.aborted) {
        return;
      }
      const message =
        err instanceof Error ? err.message : "Unable to reach backend health endpoint.";
      setState({
        data: null,
        error: message,
        loading: false,
        latencyMs: null,
        lastCheckedAt: new Date().toISOString(),
      });
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void runCheck(controller.signal);
    return () => controller.abort();
  }, [runCheck]);

  const refresh = useCallback(() => {
    void runCheck();
  }, [runCheck]);

  return { ...state, refresh };
}
