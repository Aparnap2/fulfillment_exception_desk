const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) || "";

export class ApiError extends Error {
  status: number;
  code: string;

  constructor(message: string, status: number, code = "api_error") {
    super(message);
    this.status = status;
    this.code = code;
  }
}

function getCookie(name: string): string | null {
  const match = document.cookie
    .split("; ")
    .find((row) => row.startsWith(`${name}=`));
  return match ? decodeURIComponent(match.split("=").slice(1).join("=")) : null;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const url = `${API_BASE}${path}`;
  const method = (init?.method || "GET").toUpperCase();
  const headers = new Headers(init?.headers);

  if (["POST", "PATCH", "PUT", "DELETE"].includes(method)) {
    const csrf = getCookie("fed_csrf");
    if (csrf && !headers.has("X-CSRF-Token")) {
      headers.set("X-CSRF-Token", csrf);
    }
  }

  const response = await fetch(url, {
    ...init,
    headers,
    credentials: "include",
  });

  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    let code = "api_error";
    if (response.status === 429) {
      const retryAfter = response.headers.get("Retry-After") || "60";
      message = `Rate limit exceeded. Please retry after ${retryAfter}s.`;
      code = "rate_limit_exceeded";
    }
    try {
      const data = (await response.json()) as { message?: string; code?: string; detail?: string };
      message = data.message || data.detail || message;
      code = data.code || code;
    } catch {
      // ignore non-JSON error body
    }
    if (response.status === 401 && path !== "/api/v1/auth/me" && path !== "/api/v1/auth/login") {
      window.dispatchEvent(new CustomEvent("fed:session-expired"));
    }
    throw new ApiError(message, response.status, code);
  }
  return (await response.json()) as T;
}

export function getJson<T>(path: string): Promise<T> {
  return request<T>(path, { method: "GET" });
}

export function postJson<T>(path: string, body: unknown): Promise<T> {
  return request<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function postFormData<T>(path: string, formData: FormData): Promise<T> {
  return request<T>(path, {
    method: "POST",
    body: formData,
  });
}
