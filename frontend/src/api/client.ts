/** Thin fetch wrapper: same-origin session cookie + CSRF header, and one typed error. */

export interface ApiErrorBody {
  code: string;
  message: string;
  fields: Record<string, string[]>;
  [extra: string]: unknown;
}

export class ApiError extends Error {
  readonly status: number;
  readonly body: ApiErrorBody;

  constructor(status: number, body: ApiErrorBody) {
    super(body.message);
    this.status = status;
    this.body = body;
  }

  get code() {
    return this.body.code;
  }
}

function readCookie(name: string): string | undefined {
  return document.cookie
    .split("; ")
    .find((c) => c.startsWith(`${name}=`))
    ?.split("=")[1];
}

let csrfReady: Promise<void> | null = null;

async function ensureCsrf() {
  if (readCookie("csrftoken")) return;
  csrfReady ??= fetch("/api/v1/auth/csrf/", { credentials: "same-origin" }).then(() => undefined);
  await csrfReady;
}

type Method = "GET" | "POST" | "PATCH" | "DELETE";

export async function api<T>(method: Method, path: string, body?: unknown, headers: Record<string, string> = {}): Promise<T> {
  const unsafe = method !== "GET";
  if (unsafe) await ensureCsrf();
  let response: Response;
  try {
    response = await fetch(`/api/v1/${path}`, {
      method,
      credentials: "same-origin",
      headers: {
        Accept: "application/json",
        ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
        ...(unsafe ? { "X-CSRFToken": decodeURIComponent(readCookie("csrftoken") ?? "") } : {}),
        ...headers,
      },
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError(0, {
      code: "network_error",
      message: "Can't reach the server. Check your connection and try again.",
      fields: {},
    });
  }
  if (response.status === 204) return undefined as T;
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const error = data?.error as ApiErrorBody | undefined;
    throw new ApiError(
      response.status,
      error ?? { code: "server_error", message: `The server returned an error (${response.status}).`, fields: {} },
    );
  }
  return data as T;
}

export const get = <T>(path: string) => api<T>("GET", path);
export const post = <T>(path: string, body: unknown = {}, headers?: Record<string, string>) =>
  api<T>("POST", path, body, headers);
export const patch = <T>(path: string, body: unknown) => api<T>("PATCH", path, body);
export const del = <T>(path: string) => api<T>("DELETE", path);

/** Build a query string, skipping empty values. */
export function qs(params: Record<string, string | number | boolean | undefined | null>) {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") search.set(key, String(value));
  }
  const s = search.toString();
  return s ? `?${s}` : "";
}
