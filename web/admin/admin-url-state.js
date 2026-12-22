import { pick, writeQuery } from "../shared/query-state.js";

export const ADMIN_QUERY_KEYS = ["project_id", "tab", "site_q", "site_filter", "site_brand"];
export const ADMIN_TABS = ["projects", "sites", "fx", "jobs"];

export function readAdminState(search = location.search) {
  const raw = pick(search, ADMIN_QUERY_KEYS);
  let tab = raw.tab || "projects";
  if (!ADMIN_TABS.includes(tab)) tab = "projects";
  return {
    projectId: raw.project_id || "",
    tab,
    siteQ: raw.site_q || "",
    siteFilter: raw.site_filter || "all",
    siteBrand: raw.site_brand || "",
  };
}

export function writeAdminState(st, { replace = true } = {}) {
  writeQuery(
    ADMIN_QUERY_KEYS,
    {
      project_id: st.projectId || "",
      tab: st.tab && st.tab !== "projects" ? st.tab : "",
      site_q: st.siteQ || "",
      site_filter: st.siteFilter && st.siteFilter !== "all" ? st.siteFilter : "",
      site_brand: st.siteBrand || "",
    },
    { replace }
  );
}

export function clearAdminKeys({ replace = true } = {}) {
  writeQuery(ADMIN_QUERY_KEYS.filter((k) => k !== "project_id"), {}, { replace });
}
