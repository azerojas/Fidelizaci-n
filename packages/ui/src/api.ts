import { noteResponse } from "./pressure";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

export interface Session {
  id: string;
  role: "owner" | "admin" | "cashier" | "customer";
  tenant_id: string | null;
  branch_id: string | null;
  expires_at: number;
}

interface Options {
  method?: "GET" | "POST" | "PUT" | "DELETE";
  body?: unknown;
  key?: string;
}

const GENERIC = "Algo falló de nuestro lado. Vuelve a intentarlo en un momento.";
const TITLES: Record<string, string> = {
  validation_error: "Revisa los datos: hay un campo incompleto o con un formato distinto.",
  overloaded: "Hay mucha gente a la vez. Vuelve a intentarlo en unos segundos.",
  too_many_requests: "Hiciste muchos intentos seguidos. Espera un momento y vuelve a probar.",
  internal_error: GENERIC,
};

async function failure(response: Response): Promise<ApiError> {
  const body = (await response.json().catch(() => ({}))) as { title?: string; detail?: string };
  const code = body.title ?? "error";
  return new ApiError(response.status, code, TITLES[code] ?? body.detail ?? GENERIC);
}

export function createApi(audience: "c" | "b") {
  const base = `/api/${audience}/v1`;

  async function send(path: string, { method = "GET", body, key }: Options): Promise<Response> {
    const headers: Record<string, string> = { "X-Requested-With": "fidelizacion" };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (key) headers["Idempotency-Key"] = key;
    try {
      const response = await fetch(base + path, {
        method,
        headers,
        body: body === undefined ? null : JSON.stringify(body),
        cache: "no-store",
        signal: AbortSignal.timeout(20_000),
      });
      if (method === "GET") noteResponse(response.status, response.headers.get("retry-after"));
      return response;
    } catch {
      throw new ApiError(0, "offline", "Sin conexión. Revisa tu internet y vuelve a intentarlo.");
    }
  }

  async function renew(): Promise<boolean> {
    const run = async () => {
      if ((await send("/session", {})).ok) return true;
      const response = await send("/session/refresh", { method: "POST" });
      if (response.ok) return true;
      if (response.status === 401) return false;
      throw await failure(response);
    };
    return navigator.locks ? navigator.locks.request(`fid-${audience}-refresh`, run) : run();
  }

  async function call<T>(path: string, options: Options = {}): Promise<T> {
    let response = await send(path, options);
    const renewable = response.status === 401 && !path.startsWith("/auth/");
    if (renewable && (await renew())) response = await send(path, options);
    if (!response.ok) throw await failure(response);
    return (response.status === 204 ? undefined : await response.json()) as T;
  }

  return {
    get: <T>(path: string) => call<T>(path),
    post: <T>(path: string, body?: unknown, key?: string) =>
      call<T>(path, { method: "POST", body, key }),
    put: <T>(path: string, body: unknown) => call<T>(path, { method: "PUT", body }),
    remove: <T>(path: string) => call<T>(path, { method: "DELETE" }),
    session: async (): Promise<Session | null> => {
      try {
        return await call<Session>("/session");
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) return null;
        throw error;
      }
    },
    logout: () => call<void>("/session/logout", { method: "POST" }),
  };
}

export type Api = ReturnType<typeof createApi>;
export const newKey = () => crypto.randomUUID();
export const messageOf = (error: unknown) => (error instanceof ApiError ? error.message : GENERIC);
