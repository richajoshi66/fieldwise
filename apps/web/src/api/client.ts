// The only module that talks to the network (enforced by eslint `no-restricted-globals`).
import type { z } from "zod";
import { ErrorEnvelope } from "./schemas";

const BASE = (import.meta.env.VITE_API_URL as string | undefined) ?? "";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details: Record<string, unknown> = {},
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export interface Response<T> {
  data: T;
  etag: string | null;
}

// The deployment's admin token, when it has one (uploads need it). Kept for this
// browser tab only, never in the bundle or in local storage.
const TOKEN_KEY = "fieldwise.adminToken";

export function setAdminToken(token: string): void {
  sessionStorage.setItem(TOKEN_KEY, token);
}

export function url(path: string): string {
  return `${BASE}${path}`;
}

export async function request<S extends z.ZodType>(
  path: string,
  schema: S,
  init: RequestInit = {},
): Promise<Response<z.infer<S>>> {
  let response: globalThis.Response;
  try {
    const headers = new Headers(init.headers);
    headers.set("Accept", "application/json");
    const token = sessionStorage.getItem(TOKEN_KEY);
    if (token) headers.set("Authorization", `Bearer ${token}`);
    response = await fetch(url(path), { ...init, headers });
  } catch {
    throw new ApiError(0, "network", "The API is not reachable. Is it running on port 8000?");
  }
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const parsed = ErrorEnvelope.safeParse(body);
    if (parsed.success) {
      const { code, message, ...details } = parsed.data.error;
      throw new ApiError(response.status, code, message, details);
    }
    throw new ApiError(response.status, "unexpected", `The API answered ${response.status}.`);
  }
  return { data: schema.parse(body), etag: response.headers.get("ETag") };
}

export function json(method: string, body: unknown, headers: Record<string, string> = {}) {
  return {
    method,
    body: JSON.stringify(body),
    headers: { "Content-Type": "application/json", ...headers },
  } satisfies RequestInit;
}
