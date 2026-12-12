export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

let adminToken: string | null = null;

export function setAdminToken(token: string | null): void {
  adminToken = token?.trim() || null;
}

export function hasAdminToken(): boolean {
  return adminToken !== null;
}

export async function apiFetch(input: RequestInfo | URL, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  if (adminToken) headers.set("Authorization", `Bearer ${adminToken}`);
  const response = await fetch(input, { ...init, headers, cache: "no-store" });
  if (!response.ok) {
    const status = response.status;
    let message = `Request failed (${status})`;
    try {
      const body: unknown = await response.clone().json();
      if (body && typeof body === "object") {
        const detail = (body as { detail?: unknown; error?: { message?: unknown } }).detail;
        const apiMessage = (body as { error?: { message?: unknown } }).error?.message;
        if (typeof detail === "string") message = detail;
        else if (typeof apiMessage === "string") message = apiMessage;
      }
    } catch {
      // Keep a stable status message when an upstream returns a non-JSON body.
    }
    throw new ApiError(status, message);
  }
  return response;
}

export async function apiJson<T>(url: string, signal?: AbortSignal): Promise<T> {
  const response = await apiFetch(url, { signal });
  return (await response.json()) as T;
}
