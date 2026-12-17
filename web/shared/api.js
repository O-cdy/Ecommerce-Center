/** AbortController channels — same key aborts prior in-flight request. */

const controllers = new Map();

export async function apiFetch(key, path, opts = {}) {
  const prev = controllers.get(key);
  if (prev) prev.abort();
  const ac = new AbortController();
  controllers.set(key, ac);
  const headers = { ...(opts.headers || {}) };
  if (opts.body && !headers["Content-Type"]) headers["Content-Type"] = "application/json";
  try {
    const r = await fetch(path, { ...opts, headers, signal: ac.signal });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) {
      const detail = data.detail;
      const msg =
        typeof detail === "string"
          ? detail
          : Array.isArray(detail)
            ? detail.map((d) => d.msg || JSON.stringify(d)).join("; ")
            : r.statusText || `HTTP ${r.status}`;
      throw new Error(msg);
    }
    return data;
  } finally {
    if (controllers.get(key) === ac) controllers.delete(key);
  }
}

export function abortAll() {
  for (const ac of controllers.values()) ac.abort();
  controllers.clear();
}
