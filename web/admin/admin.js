import { apiFetch } from "../shared/api.js";
import { clear, el } from "../shared/dom.js";
import { formatDateTime } from "../shared/format.js";
import { listenShellMessages, notifyShell } from "../shared/url-state.js";
import { renderSitesWorkbench } from "./sites-workbench.js";

const params = new URLSearchParams(location.search);
const host = params.get("host") || "";
const state = {
  tab: "projects",
  projectId: params.get("project_id") || localStorage.getItem("si_project_id") || "",
  host: host === "shell" ? "shell" : "",
};

function applyHost() {
  if (state.host === "shell") {
    document.body.dataset.host = "shell";
    document.body.classList.add("admin-host-shell");
  } else {
    delete document.body.dataset.host;
    document.body.classList.remove("admin-host-shell");
  }
}

function flash(msg, bad = true) {
  const node = document.getElementById("flash");
  node.hidden = !msg;
  node.className = "flash" + (bad ? " bad" : "");
  node.textContent = msg || "";
}

async function api(path, opts) {
  try {
    flash("");
    return await apiFetch("admin", path, opts);
  } catch (e) {
    if (e.name !== "AbortError") flash(e.message || String(e));
    throw e;
  }
}

function setTabs() {
  document.querySelectorAll(".tabs [data-tab]").forEach((btn) => {
    btn.setAttribute("aria-pressed", String(btn.dataset.tab === state.tab));
    btn.onclick = () => {
      state.tab = btn.dataset.tab;
      setTabs();
      render();
    };
  });
}

async function render() {
  const panel = document.getElementById("panel");
  clear(panel);
  if (state.tab === "projects") return renderProjects(panel);
  if (state.tab === "sites") return renderSites(panel);
  if (state.tab === "fx") return renderFx(panel);
  return renderJobs(panel);
}

async function renderProjects(panel) {
  const data = await api("/api/projects");
  const list = el("div", { className: "grid" });
  for (const p of data.projects || []) {
    const card = el("div", { className: "card" }, [
      el("div", {}, [
        el("strong", { text: p.name }),
        el("span", { className: "muted", text: ` · ${p.id}` }),
        el("span", { className: "pill" + (p.enabled ? " ok" : " bad"), text: p.enabled ? "启用" : "停用" }),
      ]),
      el("div", { className: "muted", text: `基准 ${p.base_currency} · fx ${p.fx_mode}` }),
      el("div", { className: "row-actions" }, [
        el("button", {
          type: "button",
          className: "btn wide",
          text: "编辑",
          onClick: () => editProject(p),
        }),
        el("button", {
          type: "button",
          className: "btn wide",
          text: p.enabled ? "停用" : "启用",
          onClick: async () => {
            await api(`/api/projects/${p.id}`, {
              method: "PATCH",
              body: JSON.stringify({ enabled: !p.enabled }),
            });
            render();
          },
        }),
      ]),
    ]);
    list.appendChild(card);
  }
  const form = el("div", { className: "card" }, [
    el("strong", { text: "新建项目" }),
    field("ID", el("input", { id: "np-id" })),
    field("名称", el("input", { id: "np-name" })),
    el("button", {
      type: "button",
      className: "btn primary wide",
      text: "创建",
      onClick: async () => {
        const id = document.getElementById("np-id").value.trim();
        const name = document.getElementById("np-name").value.trim();
        await api("/api/projects", { method: "POST", body: JSON.stringify({ id, name }) });
        state.projectId = id;
        localStorage.setItem("si_project_id", id);
        await refreshProjectSelect();
        render();
      },
    }),
  ]);
  panel.append(list, form);
}

async function editProject(p) {
  const name = prompt("项目名称", p.name);
  if (name == null) return;
  const base = prompt("基准币", p.base_currency || "USD");
  if (base == null) return;
  const mode = prompt("fx_mode: system|manual", p.fx_mode || "system");
  if (mode == null) return;
  await api(`/api/projects/${p.id}`, {
    method: "PATCH",
    body: JSON.stringify({ name, base_currency: base, fx_mode: mode }),
  });
  render();
}

async function renderSites(panel) {
  if (!state.projectId) {
    panel.appendChild(el("div", { className: "muted", text: "先选择项目" }));
    return;
  }
  renderSitesWorkbench(panel, {
    projectId: state.projectId,
    api,
    flash,
  });
}

async function renderFx(panel) {
  if (!state.projectId) {
    panel.appendChild(el("div", { className: "muted", text: "先选择项目" }));
    return;
  }
  let meta = {};
  try {
    meta = await api(`/api/fx?project_id=${encodeURIComponent(state.projectId)}`);
  } catch {
    meta = {};
  }
  const proj = await api(`/api/projects/${state.projectId}`);
  const rates = meta.rates || {};
  const table = el("table", { id: "fx-rates-table" });
  table.appendChild(
    el("thead", {}, [el("tr", {}, ["币种", "汇率", "来源", "生效日期"].map((t) => el("th", { text: t })))])
  );
  const tb = el("tbody", {});
  const currencies = Object.keys(rates).sort();
  for (const c of currencies) {
    tb.appendChild(
      el("tr", {}, [
        el("td", { text: c }),
        el("td", { text: String(rates[c]) }),
        el("td", { text: meta.source || "—" }),
        el("td", { text: meta.as_of || "—" }),
      ])
    );
  }
  if (!currencies.length) {
    tb.appendChild(el("tr", {}, [el("td", { colSpan: "4", className: "muted", text: "暂无汇率" })]));
  }
  table.appendChild(tb);
  panel.appendChild(
    el("div", { className: "card" }, [
      el("strong", { text: "当前汇率标准" }),
      el("div", {
        className: "muted",
        text: `base=${meta.base || "—"} · source=${meta.source || "—"} · as_of=${meta.as_of || "—"} · fx_mode=${proj.fx_mode}`,
      }),
      el("div", { className: "row-actions fx-toolbar", style: "margin:8px 0" }, [
        el("button", {
          type: "button",
          className: "btn primary wide",
          text: "同步 Frankfurter",
          onClick: async () => {
            await api("/api/fx/sync", { method: "POST" });
            flash("已同步", false);
            render();
          },
        }),
        el("button", {
          type: "button",
          className: "btn wide",
          text: "切 system",
          onClick: async () => {
            await api(`/api/projects/${state.projectId}`, {
              method: "PATCH",
              body: JSON.stringify({ fx_mode: "system" }),
            });
            render();
          },
        }),
      ]),
      field("手工 rates JSON", el("textarea", { id: "fx-manual", rows: "4", text: '{"EUR":0.92,"JPY":154}' })),
      el("button", {
        type: "button",
        className: "btn wide",
        text: "写入手工汇率",
        onClick: async () => {
          const bodyRates = JSON.parse(document.getElementById("fx-manual").value);
          await api(`/api/projects/${state.projectId}/fx/manual`, {
            method: "PUT",
            body: JSON.stringify({ rates: bodyRates }),
          });
          flash("已写入手工汇率", false);
          render();
        },
      }),
      el("div", { className: "table-wrap", style: "margin:8px 0" }, [table]),
    ])
  );
}

function parseScope(j) {
  try {
    return JSON.parse(j.scope_json || "{}") || {};
  } catch {
    return {};
  }
}

function triggerLabel(scope) {
  const t = scope.trigger || "";
  if (t === "daily") return "定时";
  if (t === "manual") return "手动";
  if (t) return String(t);
  return "—";
}

function typeLabel(dataType, scope) {
  if (dataType === "probe") {
    const n = Array.isArray(scope.site_ids) ? scope.site_ids.length : null;
    return n != null ? `探测 · ${n} 站` : "探测";
  }
  if (dataType === "price") return "商品采集";
  if (dataType === "seo") return "SEO";
  return dataType || "—";
}

function durationText(j) {
  if (!j.started_at && !j.finished_at) return "未开始";
  if (j.started_at && !j.finished_at) return "进行中";
  if (!j.started_at || !j.finished_at) return "—";
  const a = Date.parse(j.started_at.endsWith("Z") || /[+-]\d{2}:?\d{2}$/.test(j.started_at) ? j.started_at : j.started_at + "Z");
  const b = Date.parse(j.finished_at.endsWith("Z") || /[+-]\d{2}:?\d{2}$/.test(j.finished_at) ? j.finished_at : j.finished_at + "Z");
  if (!Number.isFinite(a) || !Number.isFinite(b) || b < a) return "—";
  const sec = Math.round((b - a) / 1000);
  if (sec < 60) return `${sec}s`;
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return s ? `${m}m ${s}s` : `${m}m`;
}

function countsText(j) {
  const scope = parseScope(j);
  if (j.data_type === "probe") {
    const n = Array.isArray(scope.site_ids) ? scope.site_ids.length : null;
    return n != null ? `${n} 站` : "—";
  }
  const p = j.products_seen;
  const v = j.variants_seen;
  if (p == null && v == null) return "尚无统计";
  return `商品 ${p ?? "—"} · 变体 ${v ?? "—"}`;
}

function statusLabel(s) {
  if (!s) return "—";
  return s;
}

async function renderJobs(panel) {
  let sched = {};
  try {
    sched = await api("/api/scheduler");
  } catch {
    sched = {};
  }
  const nextRun = sched.next_run || sched.nextRun || "";
  const schedLine = el("div", {
    className: "muted jobs-scheduler",
    text: nextRun
      ? `下次采集（UTC+8）：${formatDateTime(nextRun)}`
      : "下次采集：调度器未回报（可能尚未启动）",
  });

  const data = await api(`/api/jobs?project_id=${encodeURIComponent(state.projectId || "")}&limit=50`);
  const jobs = data.jobs || [];

  const table = el("table", { className: "jobs-table" });
  table.appendChild(
    el("thead", {}, [
      el("tr", {}, ["时间", "状态", "类型", "规模", "耗时", "触发", "原因"].map((t) => el("th", { text: t }))),
    ])
  );
  const tb = el("tbody", {});
  const cards = el("div", { className: "jobs-cards" });
  if (!jobs.length) {
    tb.appendChild(el("tr", {}, [el("td", { colSpan: "7", className: "muted", text: "暂无任务" })]));
    cards.appendChild(el("div", { className: "muted", text: "暂无任务" }));
  }
  for (const j of jobs) {
    const scope = parseScope(j);
    const rowBits = [
      formatDateTime(j.created_at),
      statusLabel(j.status),
      typeLabel(j.data_type, scope),
      countsText(j),
      durationText(j),
      triggerLabel(scope),
      j.reason || "—",
    ];
    tb.appendChild(el("tr", {}, rowBits.map((t) => el("td", { text: t }))));
    cards.appendChild(
      el("div", { className: "job-card" }, [
        el("div", {}, [
          el("strong", { text: statusLabel(j.status) }),
          el("span", { className: "muted", text: ` · ${formatDateTime(j.created_at)}` }),
        ]),
        el("div", { className: "muted", text: `${typeLabel(j.data_type, scope)} · ${countsText(j)}` }),
        el("div", { className: "muted", text: `耗时 ${durationText(j)} · 触发 ${triggerLabel(scope)}` }),
        j.reason ? el("div", { className: "muted", text: j.reason }) : null,
      ])
    );
  }
  table.appendChild(tb);

  panel.append(
    schedLine,
    el("div", { className: "row-actions" }, [
      el("button", {
        type: "button",
        className: "btn primary wide",
        text: "入队采集",
        onClick: async () => {
          if (!state.projectId) return;
          await api("/api/jobs", {
            method: "POST",
            body: JSON.stringify({ project_id: state.projectId, data_type: "price" }),
          });
          render();
        },
      }),
    ]),
    el("div", { className: "table-wrap jobs-table-wrap" }, [table]),
    cards
  );
}

function field(label, control) {
  return el("label", { className: "field" }, [el("span", { text: label }), control]);
}

function syncProjectLabel() {
  const sel = document.getElementById("project-select");
  const label = document.getElementById("project-label");
  if (label) label.textContent = sel?.selectedOptions?.[0]?.textContent || "—";
}

async function refreshProjectSelect() {
  const data = await api("/api/projects");
  const sel = document.getElementById("project-select");
  if (!sel) return;
  clear(sel);
  for (const p of data.projects || []) {
    sel.appendChild(el("option", { value: p.id, selected: p.id === state.projectId, text: p.name }));
  }
  if (!state.projectId && data.projects?.[0]) state.projectId = data.projects[0].id;
  sel.value = state.projectId;
  syncProjectLabel();
  syncHopLinks();
}

function syncHopLinks() {
  const pid = state.projectId || "";
  const board = document.getElementById("hop-board");
  if (board) {
    if (state.host === "shell") {
      board.href = "#";
      board.onclick = (e) => {
        e.preventDefault();
        if (window.parent !== window) {
          window.parent.postMessage(
            { type: "si:navigate", view: "board", project_id: pid },
            window.location.origin
          );
        }
      };
    } else {
      board.href = pid ? `/web/board/?project_id=${encodeURIComponent(pid)}` : "/web/board/";
      board.onclick = null;
    }
  }
  const qs = new URLSearchParams();
  if (pid) qs.set("project_id", pid);
  if (state.host === "shell") qs.set("host", "shell");
  const next = qs.toString() ? `?${qs}` : "";
  if (location.search !== next) {
    history.replaceState(null, "", `/web/admin/${next}`);
  }
  if (state.host === "shell") {
    notifyShell(
      { projectId: pid, host: "shell", insightCollapsed: true },
      { view: "admin" }
    );
  }
}

async function boot() {
  applyHost();
  const h = await apiFetch("health", "/api/health");
  document.title = `管理后台 · ${h.display_name || "shop-intel"}`;
  const sel = document.getElementById("project-select");
  if (sel) {
    sel.onchange = () => {
      state.projectId = sel.value;
      localStorage.setItem("si_project_id", state.projectId);
      syncProjectLabel();
      syncHopLinks();
      render();
    };
  }
  await refreshProjectSelect();
  syncHopLinks();
  setTabs();
  listenShellMessages({
    onNavigate: (data) => {
      if (data.project_id && data.project_id !== state.projectId) {
        state.projectId = data.project_id;
        localStorage.setItem("si_project_id", state.projectId);
        if (sel) sel.value = state.projectId;
        syncProjectLabel();
        syncHopLinks();
        render();
      }
    },
  });
  await render();
}

boot().catch((e) => flash(String(e)));
