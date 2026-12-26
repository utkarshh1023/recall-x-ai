import type { ChatEvent, User } from "./types";

/** The access token lives in memory only. The refresh token is an httpOnly cookie scripts cannot read. */
let token = "";
let refreshing: Promise<User | null> | null = null;
let onSignedOut = () => {};

export const setToken = (value: string) => { token = value; };
export const whenSignedOut = (fn: () => void) => { onSignedOut = fn; };

export class ApiError extends Error {
  constructor(message: string, readonly status: number) { super(message); }
}

export function errorText(body: unknown, status: number): string {
  const detail = (body as { detail?: unknown })?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail.map((d: { loc?: string[]; msg?: string }) => `${(d.loc ?? []).slice(1).join(" ")}: ${d.msg}`).join(". ");
  }
  return status >= 500 ? "The server had a problem. Try again in a moment." : `The request failed (${status}).`;
}

/** One refresh at a time, shared by every request that finds its token expired. */
export function refresh(): Promise<User | null> {
  refreshing ??= fetch("/api/auth/refresh", { method: "POST" })
    .then(async (r) => {
      if (r.status !== 200) return null; // 204: nobody is signed in
      const body = await r.json();
      token = body.access_token;
      return body.user as User;
    })
    .catch(() => null)
    .finally(() => { refreshing = null; });
  return refreshing;
}

async function send(path: string, init: RequestInit = {}, retry = true): Promise<Response> {
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  let response: Response;
  try {
    response = await fetch(`/api${path}`, { ...init, headers });
  } catch (e) {
    if ((e as Error).name === "AbortError") throw e;
    throw new ApiError("The server is not reachable. Check that the backend is running.", 0);
  }
  if (response.status === 401 && token && retry) {
    if (await refresh()) return send(path, init, false);
    token = "";
    onSignedOut();
  }
  if (!response.ok) throw new ApiError(errorText(await response.json().catch(() => null), response.status), response.status);
  return response;
}

async function json<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const response = await send(path, { method, body: body === undefined ? undefined : body instanceof FormData ? body : JSON.stringify(body) });
  return response.status === 204 ? (undefined as T) : response.json();
}

export const api = {
  get: <T>(path: string) => json<T>(path),
  post: <T>(path: string, body?: unknown) => json<T>(path, "POST", body),
  patch: <T>(path: string, body: unknown) => json<T>(path, "PATCH", body),
  put: <T>(path: string, body: unknown) => json<T>(path, "PUT", body),
  delete: (path: string) => json<void>(path, "DELETE"),
  async download(path: string, name: string) {
    const url = URL.createObjectURL(await (await send(path)).blob());
    const a = Object.assign(document.createElement("a"), { href: url, download: name });
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  },
};

/** Splits a server-sent-event buffer into complete events and the unfinished rest. */
export function parseEvents(buffer: string): { events: ChatEvent[]; rest: string } {
  const parts = buffer.split("\n\n");
  const rest = parts.pop() ?? "";
  return { events: parts.filter((p) => p.startsWith("data: ")).map((p) => JSON.parse(p.slice(6))), rest };
}

export async function chat(body: object, onEvent: (e: ChatEvent) => void, signal: AbortSignal) {
  const response = await send("/chat", { method: "POST", body: JSON.stringify(body), signal });
  const reader = response.body!.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    const { events, rest } = parseEvents(buffer + value);
    buffer = rest;
    events.forEach(onEvent);
  }
}
