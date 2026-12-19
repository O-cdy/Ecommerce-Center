import { apiFetch } from "../shared/api.js";
import { clear, el } from "../shared/dom.js";
import { formatDateTime } from "../shared/format.js";
import { renderSitesWorkbench } from "./sites-workbench.js";

function ensureAdminDom(root) {
  root.innerHTML = "";
  root.className = "admin-host pane";
  root.innerHTML = `
    <div id="flash" class="flash" hidden></div>
    <div class="tabs">
      <button type="button" class="btn wide" data-tab="projects" aria-pressed="true">项目</button>
      <button type="button" class="btn wide" data-tab="sites" aria-pressed="false">品牌站点</button>
      <button type="button" class="btn wide" data-tab="fx" aria-pressed="false">汇率</button>
      <button type="button" class="btn wide" data-tab="jobs" aria-pressed="false">采集任务</button>
    </div>
    <div id="panel"></div>
  `;
  return root;
}

/**
 * Mount Admin into root. opts: { projectId, host, onProjectChange }
 */
export async function mountAdmin(root, opts = {}) {
  ensureAdminDom(root);
  const state = {
    tab: "projects",
    projectId: opts.projectId || localStorage.getItem("si_project_id") || "",
    host: opts.host || "",
  };

  function flash(msg, bad = true) {
    const node = document.getElementById("flash");
    if (!node) return;
    node.hidden = !msg;
    node.className = "flash" + (bad ? " bad" : "");
    node.textContent = msg || "";
  }

  async function api(path, opts2) {
    try {
      flash("");
      return await apiFetch("admin", path, opts2);
    } catch (e) {
      if (e.name !== "AbortError") flash(e.message || String(e));
      throw e;
    }
  }

  function setTabs() {
    root.querySelectorAll(".tabs [data-tab]").forEach((btn) => {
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

  function field(label, control) {
    return el("label", { className: "field" }, [el("span", { text: label }), control]);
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
          if (opts.onProjectChange) opts.onProjectChange(id, { id, name });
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
    renderSitesWorkbench(panel, { projectId: state.projectId, api, flash });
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
    const modeLabel = proj.fx_mode === "manual" ? "手工" : "系统";
    const manualDetails = el("details", { className: "fx-manual-details" }, [
      el("summary", { text: "手工汇率 JSON（高级）" }),
      field("rates JSON", el("textarea", { id: "fx-manual", rows: "4", text: '{"EUR":0.92,"JPY":154}' })),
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
    ]);
    panel.appendChild(
      el("div", { className: "card admin-form-card" }, [
        el("strong", { text: "当前汇率标准" }),
        el("div", {
          className: "muted",
          text: `基准币 ${meta.base || "—"} · 来源 ${meta.source || "—"} · 生效 ${meta.as_of || "—"} · 模式 ${modeLabel}`,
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
            text: "切回系统汇率",
            onClick: async () => {
              await api(`/api/projects/${state.projectId}`, {
                method: "PATCH",
                body: JSON.stringify({ fx_mode: "system" }),
              });
              render();
            },
          }),
        ]),
        manualDetails,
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
    const a = Date.parse(
      j.started_at.endsWith("Z") || /[+-]\d{2}:?\d{2}$/.test(j.started_at) ? j.started_at : j.started_at + "Z"
    );
    const b = Date.parse(
      j.finished_at.endsWith("Z") || /[+-]\d{2}:?\d{2}$/.test(j.finished_at) ? j.finished_at : j.finished_at + "Z"
    );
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
        j.status || "—",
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
            el("strong", { text: j.status || "—" }),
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
      el("div", { className: "oh-card admin-jobs-card" }, [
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
        cards,
      ])
    );
  }

  setTabs();
  await render();

  return {
    refresh: () => render(),
    setProjectId(id) {
      state.projectId = id;
      render();
    },
    destroy() {
      /* no listeners */
    },
  };
}

async function bootStandalone() {
  const { mountOhTopbar } = await import("/web/vendor/oh/topbar.js");
  const params = new URLSearchParams(location.search);
  let projectId = params.get("project_id") || localStorage.getItem("si_project_id") || "";

  const health = await apiFetch("health", "/api/health");
  const projects = (await apiFetch("projects", "/api/projects")).projects || [];
  if (!projectId && projects[0]) projectId = projects[0].id;

  const projectSelect = document.createElement("label");
  projectSelect.className = "oh-topbar__pill";
  projectSelect.innerHTML = `<span>项目</span>`;
  const sel = document.createElement("select");
  sel.id = "project-select";
  for (const p of projects) {
    const opt = document.createElement("option");
    opt.value = p.id;
    opt.textContent = p.name;
    if (p.id === projectId) opt.selected = true;
    sel.appendChild(opt);
  }
  projectSelect.appendChild(sel);

  const back = document.createElement("a");
  back.className = "oh-icon-btn";
  back.id = "hop-board";
  back.href = `/web/shell/?view=board&project_id=${encodeURIComponent(projectId || "")}`;
  back.title = "返回看板";
  back.setAttribute("aria-label", "返回看板");
  back.textContent = "←";

  let adminApi = null;
  const topbar = mountOhTopbar(document.getElementById("oh-topbar-root"), {
    brandText: "管理后台",
    mode: "standalone",
    view: "admin",
    projectSelect,
    leftExtra: back,
    onViewChange: (v) => {
      if (v === "board") {
        location.href = `/web/shell/?view=board&project_id=${encodeURIComponent(projectId || "")}`;
      }
    },
    onRefresh: () => adminApi && adminApi.refresh(),
  });
  void topbar;

  sel.onchange = () => {
    projectId = sel.value;
    localStorage.setItem("si_project_id", projectId);
    back.href = `/web/shell/?view=board&project_id=${encodeURIComponent(projectId || "")}`;
    const qs = new URLSearchParams();
    if (projectId) qs.set("project_id", projectId);
    history.replaceState(null, "", `/web/admin/${qs.toString() ? `?${qs}` : ""}`);
    adminApi && adminApi.setProjectId(projectId);
  };

  adminApi = await mountAdmin(document.getElementById("view-root"), {
    projectId,
    host: "app",
    onProjectChange: (id, created) => {
      projectId = id;
      if (created && created.id && ![...sel.options].some((o) => o.value === created.id)) {
        const opt = document.createElement("option");
        opt.value = created.id;
        opt.textContent = created.name || created.id;
        sel.appendChild(opt);
      }
      sel.value = id;
      back.href = `/web/shell/?view=board&project_id=${encodeURIComponent(id || "")}`;
    },
  });
  document.title = `管理后台 · ${health.display_name || "Ecommerce Center"}`;
}

const isAdminPage =
  /\/web\/admin\/?$/.test(location.pathname) || document.body?.dataset?.page === "admin";
if (isAdminPage) {
  bootStandalone().catch((e) => {
    const root = document.getElementById("view-root") || document.body;
    root.textContent = String(e);
  });
}
