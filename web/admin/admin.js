import { apiFetch } from "../shared/api.js";
import { clear, el } from "../shared/dom.js";

const state = {
  tab: "projects",
  projectId: localStorage.getItem("si_project_id") || "",
};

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
  const data = await api(`/api/projects/${state.projectId}/sites`);
  const list = el("div", { className: "grid" });
  for (const s of data.sites || []) {
    list.appendChild(
      el("div", { className: "card" }, [
        el("div", {}, [
          el("strong", { text: s.brand }),
          el("span", { className: "muted", text: ` · ${s.base_url}` }),
          el("span", { className: "pill" + (s.enabled ? " ok" : ""), text: s.probe_status || "—" }),
        ]),
        el("div", { className: "row-actions" }, [
          el("button", {
            type: "button",
            className: "btn wide",
            text: s.enabled ? "停用" : "启用",
            onClick: async () => {
              await api(`/api/projects/${state.projectId}/sites/${s.id}`, {
                method: "PATCH",
                body: JSON.stringify({ enabled: !s.enabled }),
              });
              render();
            },
          }),
          el("button", {
            type: "button",
            className: "btn wide",
            text: "探测",
            onClick: async () => {
              await api(`/api/projects/${state.projectId}/sites/${s.id}/probe`, { method: "POST" });
              render();
            },
          }),
          el("button", {
            type: "button",
            className: "btn wide",
            text: "删除",
            onClick: async () => {
              if (!confirm("确认删除站点及其数据？")) return;
              await api(`/api/projects/${state.projectId}/sites/${s.id}`, { method: "DELETE" });
              render();
            },
          }),
        ]),
      ])
    );
  }
  const add = el("div", { className: "card" }, [
    el("strong", { text: "添加站点" }),
    field("品牌", el("input", { id: "ns-brand" })),
    field("URL", el("input", { id: "ns-url" })),
    el("button", {
      type: "button",
      className: "btn primary wide",
      text: "添加",
      onClick: async () => {
        await api(`/api/projects/${state.projectId}/sites`, {
          method: "POST",
          body: JSON.stringify({
            brand: document.getElementById("ns-brand").value.trim(),
            base_url: document.getElementById("ns-url").value.trim(),
          }),
        });
        render();
      },
    }),
  ]);
  panel.append(list, add);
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
      el("div", { className: "table-wrap", style: "margin:8px 0" }, [table]),
      el("div", { className: "row-actions" }, [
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
    ])
  );
}

async function renderJobs(panel) {
  const data = await api(`/api/jobs?project_id=${encodeURIComponent(state.projectId || "")}&limit=50`);
  const table = el("table", {});
  table.appendChild(
    el("thead", {}, [
      el("tr", {}, ["时间", "状态", "products_seen", "variants_seen", "原因"].map((t) => el("th", { text: t }))),
    ])
  );
  const tb = el("tbody", {});
  for (const j of data.jobs || []) {
    tb.appendChild(
      el("tr", {}, [
        el("td", { text: (j.created_at || "").slice(0, 19) }),
        el("td", { text: j.status }),
        el("td", { text: String(j.products_seen ?? "—") }),
        el("td", { text: String(j.variants_seen ?? "—") }),
        el("td", { text: j.reason || "" }),
      ])
    );
  }
  table.appendChild(tb);
  panel.append(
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
    el("div", { className: "table-wrap" }, [table])
  );
}

function field(label, control) {
  return el("label", { className: "field" }, [el("span", { text: label }), control]);
}

function syncProjectLabel() {
  const sel = document.getElementById("project-select");
  document.getElementById("project-label").textContent = sel.selectedOptions[0]?.textContent || "—";
}

async function refreshProjectSelect() {
  const data = await api("/api/projects");
  const sel = document.getElementById("project-select");
  clear(sel);
  for (const p of data.projects || []) {
    sel.appendChild(el("option", { value: p.id, selected: p.id === state.projectId, text: p.name }));
  }
  if (!state.projectId && data.projects?.[0]) state.projectId = data.projects[0].id;
  sel.value = state.projectId;
  syncProjectLabel();
}

async function boot() {
  const h = await apiFetch("health", "/api/health");
  document.title = `管理后台 · ${h.display_name || "shop-intel"}`;
  const sel = document.getElementById("project-select");
  sel.onchange = () => {
    state.projectId = sel.value;
    localStorage.setItem("si_project_id", state.projectId);
    syncProjectLabel();
    render();
  };
  await refreshProjectSelect();
  setTabs();
  await render();
}

boot().catch((e) => flash(String(e)));
