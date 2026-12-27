const DEFAULT_API_BASE_URL = "http://localhost:8000";
const OPS_AUTH_STORAGE_KEY = "dellivery_ops_basic_auth";

export const API_BASE_URL: string = (
  import.meta.env.VITE_API_BASE_URL?.trim() || DEFAULT_API_BASE_URL
).replace(/\/+$/, "");

export class ApiError extends Error {
  public readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export function setOpsCredentials(username: string, password: string): void {
  const token = btoa(`${username}:${password}`);
  sessionStorage.setItem(OPS_AUTH_STORAGE_KEY, token);
}

export function clearOpsCredentials(): void {
  sessionStorage.removeItem(OPS_AUTH_STORAGE_KEY);
}

export function hasOpsCredentials(): boolean {
  return Boolean(sessionStorage.getItem(OPS_AUTH_STORAGE_KEY));
}

function authHeadersForPath(path: string): Record<string, string> {
  if (!path.startsWith("/api/ops")) {
    return {};
  }
  const token = sessionStorage.getItem(OPS_AUTH_STORAGE_KEY);
  return token ? { Authorization: `Basic ${token}` } : {};
}

export async function apiGet<T>(path: string, signal?: AbortSignal): Promise<T> {
  const url = `${API_BASE_URL}${path.startsWith("/") ? path : `/${path}`}`;
  const response = await fetch(url, {
    method: "GET",
    headers: {
      Accept: "application/json",
      ...authHeadersForPath(path),
    },
    signal,
  });

  if (!response.ok) {
    let msg = `Request failed with status ${response.status}`;
    try {
      const errBody = (await response.json()) as { message?: string };
      if (errBody.message) {
        msg = errBody.message;
      }
    } catch {
      // ignore non-JSON errors
    }
    throw new ApiError(msg, response.status);
  }

  return (await response.json()) as T;
}

export async function apiPost<T>(path: string, body: unknown): Promise<T> {
  const url = `${API_BASE_URL}${path.startsWith("/") ? path : `/${path}`}`;
  const response = await fetch(url, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      ...authHeadersForPath(path),
    },
    body: JSON.stringify(body),
  });

  if (!response.ok) {
    let msg = `Request failed with status ${response.status}`;
    try {
      const errBody = (await response.json()) as { message?: string };
      if (errBody.message) {
        msg = errBody.message;
      }
    } catch {
      // ignore non-JSON errors
    }
    throw new ApiError(msg, response.status);
  }

  return (await response.json()) as T;
}
