// Thin fetch wrapper. The token is kept in memory and mirrored to localStorage when available.

const KEY = "controllab.token";
let token: string | null = null;
try {
  token = window.localStorage.getItem(KEY);
} catch {
  token = null;
}

export function getToken() {
  return token;
}

export function setToken(t: string | null) {
  token = t;
  try {
    if (t) window.localStorage.setItem(KEY, t);
    else window.localStorage.removeItem(KEY);
  } catch {
    /* storage unavailable: keep the in-memory token */
  }
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

function detailText(body: any): string {
  if (!body) return "Request failed";
  const d = body.detail ?? body;
  if (typeof d === "string") return d;
  if (Array.isArray(d)) return d.map((e) => `${(e.loc || []).slice(1).join(".")}: ${e.msg}`).join("; ");
  return JSON.stringify(d);
}

export async function api<T = any>(path: string, opts: { method?: string; body?: unknown } = {}): Promise<T> {
  const headers: Record<string, string> = {};
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";
  if (token) headers["Authorization"] = `Bearer ${token}`;
  const res = await fetch(path, {
    method: opts.method || (opts.body !== undefined ? "POST" : "GET"),
    headers,
    body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
  });
  const text = await res.text();
  let data: any = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }
  if (res.status === 401 && token) {
    setToken(null);
    window.dispatchEvent(new Event("controllab:logout"));
  }
  if (!res.ok) throw new ApiError(res.status, detailText(data));
  return data as T;
}

/** URL for links that download a file (reports); adds the token as a query parameter. */
export function downloadUrl(path: string) {
  const sep = path.includes("?") ? "&" : "?";
  return token ? `${path}${sep}access_token=${encodeURIComponent(token)}` : path;
}
