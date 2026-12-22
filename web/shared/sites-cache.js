/** Coalesce /sites per project. Does not use apiFetch abort keys. */

const inflight = new Map();
const cached = new Map();
const TTL_MS = 2000;

function failMessage(r, data) {
  const detail = data && data.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map((d) => d.msg || JSON.stringify(d)).join("; ");
  return r.statusText || `HTTP ${r.status}`;
}

export function invalidateSites(projectId) {
  if (projectId) cached.delete(projectId);
  else cached.clear();
}

export async function fetchProjectSites(projectId, { force = false } = {}) {
  if (!projectId) return [];
  const hit = cached.get(projectId);
  if (!force && hit && Date.now() - hit.at < TTL_MS) return hit.sites;
  if (inflight.has(projectId)) return inflight.get(projectId);
  const pending = (async () => {
    const r = await fetch(`/api/projects/${encodeURIComponent(projectId)}/sites`);
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(failMessage(r, data));
    const sites = data.sites || [];
    cached.set(projectId, { at: Date.now(), sites });
    return sites;
  })();
  inflight.set(projectId, pending);
  try {
    return await pending;
  } finally {
    if (inflight.get(projectId) === pending) inflight.delete(projectId);
  }
}
