import { apiFetch, fetchJsonTimeout } from "../vendor/oh-admin-kit/http.js";
import { clear, el } from "../vendor/oh-admin-kit/dom.js";
import { formatDateTime } from "../shared/format.js";
import { createPageFrame, bindScrollRoot } from "../vendor/oh-admin-kit/page-frame.js";
import { renderStateBanner } from "../vendor/oh-admin-kit/state-banner.js";
import { renderSitesWorkbench } from "./sites-workbench.js";
import { readAdminState, writeAdminState } from "./admin-url-state.js";
import { fxModeLabel, jobStatusBadge, jobStatusLabel } from "./components/status-badge.js";
import { closeSideDrawer, openSideDrawer } from "../vendor/oh-admin-kit/side-drawer.js";
import { confirmDialog } from "../vendor/oh-admin-kit/confirm-dialog.js";
import { renderCollectPolicyCard } from "./components/collect-policy-card.js";
import { makeStickyList } from "./components/sticky-list.js";
import { explainError, friendlyCollectError, t } from "./admin-i18n.js";
import { fetchProjectSites } from "../shared/sites-cache.js";
import { showToast } from "../vendor/oh-admin-kit/toast.js";

function ensureAdminDom(root) {
  root.innerHTML = "";
  root.className = "admin-host pane oh-admin-canvas";
  root.innerHTML = `
    <div id="flash" class="flash" hidden></div>
    <div id="admin-today" class="admin-today muted"></div>
    <div class="tabs">
      <button type="button" class="btn wide" data-tab="projects" aria-pressed="true"></button>
      <button type="button" class="btn wide" data-tab="sites" aria-pressed="false"></button>
      <button type="button" class="btn wide" data-tab="fx" aria-pressed="false"></button>
      <button type="button" class="btn wide" data-tab="jobs" aria-pressed="false"></button>
    </div>
    <div id="panel"></div>
  `;
  const labels = {
    projects: t("项目", "Projects"),
    sites: t("品牌站点", "Sites"),
    fx: t("汇率", "FX"),
    jobs: t("采集任务", "Jobs"),
  };
  root.querySelectorAll(".tabs [data-tab]").forEach((btn) => {
    btn.textContent = labels[btn.dataset.tab] || btn.dataset.tab;
  });
  return root;
}

function shanghaiToday() {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
}

export async function mountAdmin(root, opts = {}) {
  ensureAdminDom(root);
  const fromUrl = readAdminState();
  const state = {
    tab: fromUrl.tab || "projects",
    projectId: opts.projectId || fromUrl.projectId || localStorage.getItem("si_project_id") || "",
    host: opts.host || "",
    expandedJobId: "",
    expandedJobIds: new Set(),
    expandedBrandsByJob: {},
    jobsScrollTop: 0,
    siteQ: fromUrl.siteQ || "",
    siteFilter: fromUrl.siteFilter || "all",
    siteBrand: fromUrl.siteBrand || "",
  };

  function persistUrl({ replace = true } = {}) {
    writeAdminState(
      {
        projectId: state.projectId,
        tab: state.tab,
        siteQ: state.siteQ,
        siteFilter: state.siteFilter,
        siteBrand: state.siteBrand,
      },
      { replace }
    );
  }

  function flash(msg, bad = true) {
    showToast(msg, { bad });
  }

  async function api(path, opts2, key = "admin-read") {
    return await apiFetch(key, path, opts2);
  }

  let writeBusy = false;
  async function withWrite(fn) {
    if (writeBusy) return;
    writeBusy = true;
    try {
      await fn();
    } finally {
      writeBusy = false;
    }
  }

  let jobsPollTimer = null;
  function stopJobsPoll() {
    if (jobsPollTimer) {
      clearInterval(jobsPollTimer);
      jobsPollTimer = null;
    }
  }
  function maybeStartJobsPoll(jobs) {
    const active = (jobs || []).some((j) => ["queued", "running", "cancelling"].includes(j.status));
    if (state.tab !== "jobs" || !active) {
      stopJobsPoll();
      return;
    }
    if (jobsPollTimer) return;
    jobsPollTimer = setInterval(() => {
      if (document.hidden) return;
      if (state.tab !== "jobs") {
        stopJobsPoll();
        return;
      }
      render({ silent: true });
    }, 4000);
  }

  function setTabs() {
    root.querySelectorAll(".tabs [data-tab]").forEach((btn) => {
      btn.setAttribute("aria-pressed", String(btn.dataset.tab === state.tab));
      btn.onclick = () => {
        state.tab = btn.dataset.tab;
        if (state.tab !== "jobs") stopJobsPoll();
        persistUrl({ replace: false });
        setTabs();
        render();
      };
    });
  }

  let bannerGen = 0;

  async function refreshTodayBanner() {
    const node = document.getElementById("admin-today");
    if (!node) return;
    const gen = ++bannerGen;
    try {
      const health = await fetchJsonTimeout("/api/health");
      if (gen !== bannerGen) return;
      let collected = false;
      if (state.projectId) {
        const sites = await fetchProjectSites(state.projectId);
        if (gen !== bannerGen) return;
        collected = sites.some((s) => s.today_collect_status && s.today_collect_status !== "none");
      }
      const dbNote =
        health.db_is_production === false
          ? t("当前使用非正式库", "using a non-production database")
          : health.db_is_production === true
            ? t("当前使用正式库", "using the production database")
            : t("库身份未知", "database identity unknown");
      const schedOn = !(health.worker_disabled) && health.scheduler && health.scheduler.registered;
      const schedNote = schedOn
        ? t("自动调度已开启", "automatic schedule is on")
        : t("自动调度未开启", "automatic schedule is off");
      let text;
      if (collected) {
        text = t(
          `今日已有采集记录：${schedNote}，${dbNote}。`,
          `Today already has collect records: ${schedNote}, ${dbNote}.`
        );
      } else {
        text = t(
          `今日尚未采集：${schedNote}，${dbNote}。`,
          `Not collected today: ${schedNote}, ${dbNote}.`
        );
        if (!schedOn) {
          text += t(" 可手动「入队采集」。", " You can queue a collect manually.");
        }
      }
      node.textContent = text;
      node.dataset.businessDate = shanghaiToday();
    } catch (e) {
      if (gen !== bannerGen) return;
      if (e && (e.name === "AbortError" || e.name === "TimeoutError")) return;
      node.textContent = t("今日采集结论暂时读不到。", "Today's collect summary is unavailable.");
    }
  }

  function showPanelState(panel, status, message, onRetry) {
    const host = el("div", { className: "admin-state-host state-banner-host" });
    panel.appendChild(host);
    renderStateBanner(host, {
      status,
      message,
      onRetry,
      retryLabel: t("重试", "Retry"),
    });
  }

  let renderGen = 0;

  function applyTabLabels() {
    const labels = {
      projects: t("项目", "Projects"),
      sites: t("品牌站点", "Sites"),
      fx: t("汇率", "FX"),
      jobs: t("采集任务", "Jobs"),
    };
    root.querySelectorAll(".tabs [data-tab]").forEach((btn) => {
      btn.textContent = labels[btn.dataset.tab] || btn.dataset.tab;
    });
  }

  function clearJobsDegrade() {
    delete document.body.dataset.jobsDegrade;
  }

  function maybeJobsDegrade() {
    clearJobsDegrade();
    if (state.tab !== "jobs") return;
    if (window.innerWidth < 1024) return;
    const wrap = document.querySelector(".jobs-list-wrap");
    if (!wrap) return;
    const minH = 156;
    const h = wrap.getBoundingClientRect().height;
    if (h + 1 < minH) {
      document.body.dataset.jobsDegrade = "1";
      wrap.dataset.degradeRemain = String(Math.round(h));
    }
  }

  async function render(opts = {}) {
    const silent = !!opts.silent;
    const panel = document.getElementById("panel");
    const jobsWrap = panel.querySelector(".jobs-list-wrap");
    if (jobsWrap) state.jobsScrollTop = jobsWrap.scrollTop;
    const gen = ++renderGen;
    clearJobsDegrade();
    if (state.tab !== "jobs") stopJobsPoll();
    if (!silent) {
      clear(panel);
      showPanelState(panel, "loading", t("加载中…", "Loading…"));
      refreshTodayBanner();
    }
    try {
      if (!silent || state.tab === "jobs") clear(panel);
      if (state.tab === "projects") await renderProjects(panel);
      else if (state.tab === "sites") await renderSites(panel);
      else if (state.tab === "fx") await renderFx(panel);
      else await renderJobs(panel);
      if (gen !== renderGen) return;
      maybeJobsDegrade();
    } catch (e) {
      if (gen !== renderGen) return;
      if (e && e.name === "AbortError") {
        if (silent) return;
        clear(panel);
        showPanelState(panel, "error", t("加载被中断，请重试。", "Load was interrupted. Please retry."), () => render());
        return;
      }
      clear(panel);
      showPanelState(panel, "error", explainError(e), () => render());
    }
  }

  function field(label, control) {
    return el("label", { className: "field" }, [el("span", { text: label }), control]);
  }

  function mountFrame(panel, { contentScroll = "none", toolbar = [] } = {}) {
    const page = createPageFrame({ toolbar, contentScroll });
    panel.appendChild(page.frame);
    return page;
  }

  async function renderProjects(panel) {
    const data = await api("/api/projects");
    const page = mountFrame(panel, { contentScroll: "none" });
    const list = el("div", { className: "grid admin-project-grid" });
    const projects = data.projects || [];
    if (!projects.length) {
      list.appendChild(el("div", { className: "muted", text: t("暂无项目", "No projects") }));
    }
    for (const p of projects) {
      const card = el("div", { className: "card admin-project-card" }, [
        el("div", {}, [
          el("strong", { text: p.name }),
          el("span", { className: "pill" + (p.enabled ? " ok" : " bad"), text: p.enabled ? t("启用", "On") : t("停用", "Off") }),
        ]),
        el("div", { className: "muted", text: `${t("基准", "Base")} ${p.base_currency} · ${fxModeLabel(p.fx_mode)}` }),
        el("div", { className: "row-actions" }, [
          el("button", {
            type: "button",
            className: "btn wide",
            text: t("编辑", "Edit"),
            onClick: () => editProject(p),
          }),
          el("button", {
            type: "button",
            className: "btn wide",
            text: p.enabled ? t("停用", "Disable") : t("启用", "Enable"),
            onClick: async () => {
              const ok = await confirmDialog({
                title: p.enabled ? t("停用项目", "Disable project") : t("启用项目", "Enable project"),
                message: p.enabled
                  ? t(`确认停用「${p.name}」？停用后不会参与自动采集。`, `Disable “${p.name}”? It will leave the automatic collect.`)
                  : t(`确认启用「${p.name}」？`, `Enable “${p.name}”?`),
                confirmLabel: p.enabled ? t("停用", "Disable") : t("启用", "Enable"),
                cancelLabel: t("取消", "Cancel"),
                danger: !!p.enabled,
              });
              if (!ok) return;
              await withWrite(async () => {
                try {
                  await api(
                    `/api/projects/${p.id}`,
                    { method: "PATCH", body: JSON.stringify({ enabled: !p.enabled }) },
                    "admin-write"
                  );
                  flash(p.enabled ? t("已停用项目", "Project disabled") : t("已启用项目", "Project enabled"), false);
                  render();
                } catch (e) {
                  flash(explainError(e));
                }
              });
            },
          }),
          el("button", {
            type: "button",
            className: "btn wide",
            text: t("删除", "Delete"),
            onClick: async () => {
              const ok = await confirmDialog({
                title: t("删除项目", "Delete project"),
                message: t(
                  `确认删除空项目「${p.name}」？仅无站点且无任务的项目可删，最后一个项目不能删。有数据请改用停用。`,
                  `Delete empty project “${p.name}”? Only projects with no sites and no jobs can be deleted. The last project cannot be deleted.`
                ),
                confirmLabel: t("删除", "Delete"),
                cancelLabel: t("取消", "Cancel"),
                danger: true,
              });
              if (!ok) return;
              await withWrite(async () => {
                try {
                  await api(`/api/projects/${p.id}`, { method: "DELETE" }, "admin-write");
                  flash(t("已删除项目", "Project deleted"), false);
                  if (state.projectId === p.id) {
                    const left = await api("/api/projects");
                    const remaining = left.projects || [];
                    const next = remaining[0] || null;
                    state.projectId = next ? next.id : "";
                    if (state.projectId) localStorage.setItem("si_project_id", state.projectId);
                    else localStorage.removeItem("si_project_id");
                    persistUrl();
                    if (opts.onProjectChange) opts.onProjectChange(state.projectId, { refreshProjects: true });
                  }
                  render();
                } catch (e) {
                  flash(explainError(e));
                }
              });
            },
          }),
        ]),
      ]);
      list.appendChild(card);
    }
    const createBtn = el("button", {
      type: "button",
      className: "btn primary wide",
      text: t("新建项目", "New project"),
      onClick: () => {
        const nameIn = el("input", { id: "np-name" });
        openSideDrawer({
          title: t("新建项目", "New project"),
          closeLabel: t("关闭", "Close"),
          body: [
            field(t("名称", "Name"), nameIn),
            el("button", {
              type: "button",
              className: "btn primary wide",
              text: t("创建", "Create"),
              onClick: async () => {
                const name = nameIn.value.trim();
                if (!name) {
                  flash(t("请填写项目名称", "Enter a project name"));
                  return;
                }
                const id = slugProjectId(name).trim();
                await withWrite(async () => {
                  try {
                    await api("/api/projects", { method: "POST", body: JSON.stringify({ id, name }) }, "admin-write");
                    state.projectId = id;
                    localStorage.setItem("si_project_id", id);
                    persistUrl();
                    closeSideDrawer();
                    if (opts.onProjectChange) opts.onProjectChange(id, { id, name });
                    flash(t("已创建项目", "Project created"), false);
                    render();
                  } catch (e) {
                    flash(explainError(e));
                  }
                });
              },
            }),
          ],
        });
      },
    });
    page.content.append(list, el("div", { className: "row-actions" }, [createBtn]));
  }

  async function editProject(p) {
    const nameIn = el("input", { value: p.name || "" });
    const baseIn = el("input", { value: p.base_currency || "USD" });
    const modeSel = el("select", {});
    for (const [v, label] of [
      ["system", t("系统汇率", "System FX")],
      ["manual", t("手工汇率", "Manual FX")],
    ]) {
      const opt = el("option", { value: v, text: label });
      if ((p.fx_mode || "system") === v) opt.selected = true;
      modeSel.appendChild(opt);
    }
    openSideDrawer({
      title: t("编辑项目", "Edit project"),
      closeLabel: t("关闭", "Close"),
      body: [
        field(t("名称", "Name"), nameIn),
        field(t("基准币", "Base currency"), baseIn),
        field(t("汇率模式", "FX mode"), modeSel),
        el("button", {
          type: "button",
          className: "btn primary wide",
          text: t("保存", "Save"),
          onClick: async () => {
            const name = nameIn.value.trim();
            if (!name) {
              flash(t("请填写项目名称", "Enter a project name"));
              return;
            }
            await withWrite(async () => {
              try {
                await api(
                  `/api/projects/${p.id}`,
                  {
                    method: "PATCH",
                    body: JSON.stringify({
                      name,
                      base_currency: baseIn.value.trim() || "USD",
                      fx_mode: modeSel.value,
                    }),
                  },
                  "admin-write"
                );
                closeSideDrawer();
                flash(t("已保存项目", "Project saved"), false);
                render();
              } catch (e) {
                flash(explainError(e));
              }
            });
          },
        }),
      ],
    });
  }

  async function renderSites(panel) {
    if (!state.projectId) {
      panel.appendChild(el("div", { className: "muted", text: t("先选择项目", "Select a project first") }));
      return;
    }
    const page = mountFrame(panel, { contentScroll: "inner" });
    const workbench = renderSitesWorkbench(page.content, {
      projectId: state.projectId,
      api,
      flash,
      initialQ: state.siteQ,
      initialFilter: state.siteFilter,
      initialBrand: state.siteBrand,
      onStateChange: (next) => {
        state.siteQ = next.q || "";
        state.siteFilter = next.filter || "all";
        state.siteBrand = next.brand || "";
        persistUrl({ replace: true });
      },
    });
    if (workbench && workbench.ready) await workbench.ready;
    const wrap = page.content.querySelector(".sites-table-wrap");
    if (wrap) page.setScrollRoot(wrap);
  }

  async function renderFx(panel) {
    if (!state.projectId) {
      panel.appendChild(el("div", { className: "muted", text: t("先选择项目", "Select a project first") }));
      return;
    }
    let meta;
    try {
      meta = await api(`/api/fx?project_id=${encodeURIComponent(state.projectId)}`);
    } catch (e) {
      showPanelState(panel, "error", t("汇率拉取失败，请重试。", "Failed to load FX rates. Please retry."), () => render());
      return;
    }
    const proj = await api(`/api/projects/${state.projectId}`);
    const rates = meta.rates || {};
    const table = el("table", { id: "fx-rates-table" });
    table.appendChild(
      el("thead", {}, [el("tr", {}, [t("币种", "Currency"), t("汇率", "Rate"), t("来源", "Source"), t("生效日期", "As of")].map((x) => el("th", { text: x })))])
    );
    const tb = el("tbody", {});
    const currencies = Object.keys(rates).sort();
    const fallback = new Set((meta.fallback_currencies || []).map((x) => String(x).toUpperCase()));
    const manual = proj.fx_mode === "manual";
    const fxSourceText = manual
      ? t("手工", "Manual")
      : fallback.size
        ? t("Frankfurter 实时，部分币种静态兜底", "Frankfurter live, some currencies from static fallback")
        : t("Frankfurter 实时", "Frankfurter live");
    for (const c of currencies) {
      const source = manual ? t("手工", "Manual") : fallback.has(String(c).toUpperCase()) ? t("静态兜底", "Static fallback") : t("Frankfurter 实时", "Frankfurter live");
      tb.appendChild(
        el("tr", {}, [
          el("td", { text: c }),
          el("td", { text: String(rates[c]) }),
          el("td", { text: source }),
          el("td", { text: meta.as_of || "—" }),
        ])
      );
    }
    if (!currencies.length) {
      tb.appendChild(el("tr", {}, [el("td", { colSpan: "4", className: "muted", text: t("暂无汇率", "No FX rates") })]));
    }
    table.appendChild(tb);
    const kvBody = el("tbody", { id: "fx-manual-rows" });
    const kvCurrencies = currencies.length ? currencies : [proj.base_currency || "USD"];
    for (const c of kvCurrencies) {
      kvBody.appendChild(
        el("tr", {}, [
          el("td", {}, [el("input", { className: "fx-cur", value: c, "aria-label": t("币种", "Currency") })]),
          el("td", {}, [
            el("input", {
              className: "fx-rate",
              type: "number",
              step: "any",
              value: rates[c] == null ? "" : String(rates[c]),
              "aria-label": t("汇率", "Rate"),
            }),
          ]),
        ])
      );
    }
    const kvTable = el("table", { className: "fx-kv-table", id: "fx-manual" }, [
      el("thead", {}, [el("tr", {}, [el("th", { text: t("币种", "Currency") }), el("th", { text: t("汇率", "Rate") })])]),
      kvBody,
    ]);
    function collectManualRates() {
      const out = {};
      kvBody.querySelectorAll("tr").forEach((row) => {
        const cur = String(row.querySelector(".fx-cur")?.value || "")
          .trim()
          .toUpperCase();
        const rate = Number(row.querySelector(".fx-rate")?.value);
        if (!cur && !row.querySelector(".fx-rate")?.value) return;
        if (!/^[A-Z]{3}$/.test(cur) || !Number.isFinite(rate) || rate <= 0) {
          throw new Error("invalid");
        }
        out[cur] = rate;
      });
      return out;
    }
    const manualDetails = el("div", { className: "fx-manual-form" }, [
      el("strong", { text: t("手工汇率", "Manual FX") }),
      kvTable,
      el("button", {
        type: "button",
        className: "btn wide",
        text: t("增加币种", "Add currency"),
        onClick: () => {
          kvBody.appendChild(
            el("tr", {}, [
              el("td", {}, [el("input", { className: "fx-cur", value: "", "aria-label": t("币种", "Currency") })]),
              el("td", {}, [el("input", { className: "fx-rate", type: "number", step: "any", value: "", "aria-label": t("汇率", "Rate") })]),
            ])
          );
        },
      }),
      el("button", {
        type: "button",
        className: "btn wide",
        text: t("写入手工汇率", "Save manual FX"),
        onClick: async () => {
          let bodyRates;
          try {
            bodyRates = collectManualRates();
          } catch {
            flash(t("请按币种填写有效汇率", "Enter a valid rate for each currency"));
            return;
          }
          if (!Object.keys(bodyRates).length) {
            flash(t("请至少填写一个币种汇率", "Enter at least one currency rate"));
            return;
          }
          await withWrite(async () => {
            try {
              await api(
                `/api/projects/${state.projectId}/fx/manual`,
                { method: "PUT", body: JSON.stringify({ rates: bodyRates }) },
                "admin-write"
              );
              flash(t("已写入手工汇率", "Manual FX saved"), false);
              render();
            } catch (e) {
              flash(explainError(e));
            }
          });
        },
      }),
      el("button", {
        type: "button",
        className: "btn wide",
        text: t("清空手工汇率", "Reset manual FX"),
        onClick: async () => {
          const ok = await confirmDialog({
            title: t("清空手工汇率", "Reset manual FX"),
            message: t(
              "确认切回系统汇率？不会删除全局手工汇率快照，其他同基准币项目不受影响。",
              "Switch this project back to system FX? The global manual snapshot is kept so other projects on the same base currency are unaffected."
            ),
            confirmLabel: t("切回系统汇率", "Use system FX"),
            cancelLabel: t("取消", "Cancel"),
            danger: true,
          });
          if (!ok) return;
          await withWrite(async () => {
            try {
              await api(
                `/api/projects/${state.projectId}`,
                { method: "PATCH", body: JSON.stringify({ fx_mode: "system" }) },
                "admin-write"
              );
              flash(t("已切回系统汇率", "Switched back to system FX"), false);
              render();
            } catch (e) {
              flash(explainError(e));
            }
          });
        },
      }),
    ]);
    const toolbar = [
      el("button", {
        type: "button",
        className: "btn primary wide",
        text: t("同步 Frankfurter", "Sync Frankfurter"),
        onClick: async () => {
          await withWrite(async () => {
            try {
              await api("/api/fx/sync", { method: "POST" }, "admin-write");
              flash(t("已同步", "Synced"), false);
              render();
            } catch (e) {
              flash(explainError(e));
            }
          });
        },
      }),
    ];
    if (manual) {
      toolbar.push(
        el("button", {
          type: "button",
          className: "btn wide",
          text: t("切回系统汇率", "Switch back to system FX"),
          onClick: async () => {
            const ok = await confirmDialog({
              title: t("切回系统汇率", "Switch back to system FX"),
              message: t(
                "确认切回系统汇率？不会删除全局手工汇率快照，其他同基准币项目不受影响。",
                "Switch this project back to system FX? The global manual snapshot is kept so other projects on the same base currency are unaffected."
              ),
              confirmLabel: t("切回系统汇率", "Use system FX"),
              cancelLabel: t("取消", "Cancel"),
              danger: true,
            });
            if (!ok) return;
            await withWrite(async () => {
              try {
                await api(
                  `/api/projects/${state.projectId}`,
                  { method: "PATCH", body: JSON.stringify({ fx_mode: "system" }) },
                  "admin-write"
                );
                flash(t("已切回系统汇率", "Switched back to system FX"), false);
                render();
              } catch (e) {
                flash(explainError(e));
              }
            });
          },
        })
      );
    }
    const page = mountFrame(panel, { contentScroll: "inner" });
    const wrap = makeStickyList(el("div", { className: "table-wrap fx-table-wrap" }, [table]));
    page.content.appendChild(
      el("div", { className: "fx-layout" }, [
        el("div", { className: "card admin-form-card fx-summary" }, [
          el("strong", { text: t("当前汇率标准", "Current FX standard") }),
          el("div", {
            className: "muted",
            text: `${t("基准币", "Base")} ${meta.base || "—"} · ${t("来源", "Source")} ${fxSourceText} · ${t("生效", "As of")} ${meta.as_of || "—"} · ${t("模式", "Mode")} ${fxModeLabel(proj.fx_mode)}`,
          }),
          el("div", { className: "row-actions fx-toolbar", style: "margin:8px 0" }, toolbar),
          manualDetails,
        ]),
        wrap,
      ])
    );
    page.setScrollRoot(wrap);
  }

  function parseScope(j) {
    try {
      return JSON.parse(j.scope_json || "{}") || {};
    } catch {
      return {};
    }
  }

  function triggerLabel(scope) {
    const v = scope.trigger || "";
    if (v === "daily") return t("定时", "Scheduled");
    if (v === "manual") return t("手动", "Manual");
    if (v === "retry_failed") return t("失败补采", "Retry failed");
    if (v) return String(v);
    return "—";
  }

  function typeLabel(dataType, scope) {
    if (dataType === "probe") {
      const n = Array.isArray(scope.site_ids) ? scope.site_ids.length : null;
      return n != null ? t(`探测 · ${n} 站`, `Probe · ${n} sites`) : t("探测", "Probe");
    }
    if (dataType === "price") return t("商品采集", "Price collect");
    if (dataType === "seo") return "SEO";
    return dataType || "—";
  }

  function durationText(j) {
    if (!j.started_at && !j.finished_at) return t("未开始", "Not started");
    if (j.started_at && !j.finished_at) return t("进行中", "Running");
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

  function jobUnknown(j) {
    return j.data_type !== "probe" && j.ok_site_count == null && j.failed_site_count == null;
  }

  function slugProjectId(name) {
    const ascii = String(name || "")
      .trim()
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "");
    if (ascii) return ascii;
    return `p-${Date.now().toString(36)}`;
  }

  function absentReasonText(detail) {
    const job = detail.job || {};
    const created = job.created_at || detail.site_runs_absent_created_at || "";
    const failed = job.failed_site_count == null ? t("未知", "unknown") : String(job.failed_site_count);
    let reason = t(
      "该任务没有站点明细：任务早于站点明细表，或明细未写入。",
      "This job has no site details: it predates the detail table, or details were not written."
    );
    reason += t(
      ` 任务级汇总：商品 ${job.products_seen ?? "未知"} · 变体 ${job.variants_seen ?? "未知"} · 失败数 ${failed}。`,
      ` Job summary: products ${job.products_seen ?? "unknown"} · variants ${job.variants_seen ?? "unknown"} · failures ${failed}.`
    );
    if (created) reason += t(` 任务时间 ${formatDateTime(created)}。`, ` Job time ${formatDateTime(created)}.`);
    return reason;
  }

  function statusText(j) {
    if (jobUnknown(j)) return t("结果未知", "Result unknown");
    return jobStatusLabel(j.status);
  }

  function countsText(j) {
    const scope = parseScope(j);
    if (j.data_type === "probe") {
      const n = Array.isArray(scope.site_ids) ? scope.site_ids.length : null;
      return n != null ? t(`${n} 站`, `${n} sites`) : "—";
    }
    const p = j.products_seen;
    const v = j.variants_seen;
    const ok = j.ok_site_count == null ? t("未知", "unknown") : String(j.ok_site_count);
    const fail = j.failed_site_count == null ? t("未知", "unknown") : String(j.failed_site_count);
    const stats = p == null && v == null ? t("结果未知", "Result unknown") : t(`商品 ${p ?? "—"} · 变体 ${v ?? "—"}`, `Products ${p ?? "—"} · variants ${v ?? "—"}`);
    return `${stats} · ${t("成功站", "OK sites")} ${ok} · ${t("失败站", "Failed sites")} ${fail}`;
  }

  function visibleColCount() {
    return 8;
  }

  function hostnameOf(url, fallback) {
    try {
      return new URL(url).hostname || fallback;
    } catch {
      return fallback;
    }
  }

  function siteRunLabel(run) {
    const host = hostnameOf(run.base_url, run.site_id || "—");
    return `${run.region || "—"} · ${host}`;
  }

  function brandHasIssue(runs) {
    return runs.some((r) => r.status === "failed" || r.status === "deferred");
  }

  function brandExpanded(jobId, brand, runs) {
    const map = state.expandedBrandsByJob[jobId] || {};
    if (Object.prototype.hasOwnProperty.call(map, brand)) return !!map[brand];
    return brandHasIssue(runs);
  }

  function setBrandExpanded(jobId, brand, open) {
    if (!state.expandedBrandsByJob[jobId]) state.expandedBrandsByJob[jobId] = {};
    state.expandedBrandsByJob[jobId][brand] = !!open;
  }

  async function fillDetail(host, jobId) {
    clear(host);
    try {
      const detail = await api(`/api/jobs/${jobId}`, undefined, "admin-detail");
      const runs = detail.site_runs || [];
      if (!runs.length) {
        host.appendChild(el("div", { className: "muted", text: absentReasonText(detail) }));
        return;
      }
      const groups = new Map();
      for (const r of runs) {
        const brand = r.brand || r.site_id || "—";
        if (!groups.has(brand)) groups.set(brand, []);
        groups.get(brand).push(r);
      }
      const ordered = [...groups.entries()].sort((a, b) => {
        const ai = brandHasIssue(a[1]) ? 0 : 1;
        const bi = brandHasIssue(b[1]) ? 0 : 1;
        if (ai !== bi) return ai - bi;
        return String(a[0]).localeCompare(String(b[0]), "zh");
      });
      for (const [brand, items] of ordered) {
        const okN = items.filter((r) => r.status === "ok").length;
        const pages = items.reduce((n, r) => n + (Number(r.pages_fetched) || 0), 0);
        const variants = items.reduce((n, r) => n + (Number(r.variants_seen) || 0), 0);
        const failN = items.filter((r) => r.status === "failed").length;
        const deferN = items.filter((r) => r.status === "deferred").length;
        const open = brandExpanded(jobId, brand, items);
        const body = el("div", { className: "job-brand-body", hidden: !open });
        const table = el("table", { className: "jobs-table" });
        table.appendChild(
          el("thead", {}, [
            el("tr", {}, [t("站点", "Site"), t("状态", "Status"), t("页数", "Pages"), t("变体", "Variants"), t("原因", "Reason")].map((x) => el("th", { text: x }))),
          ])
        );
        const rtb = el("tbody", {});
        for (const r of items) {
          rtb.appendChild(
            el("tr", {}, [
              el("td", { text: siteRunLabel(r) }),
              el("td", {}, [jobStatusBadge(r.status)]),
              el("td", { text: r.pages_fetched == null ? "—" : String(r.pages_fetched) }),
              el("td", { text: r.variants_seen == null ? "—" : String(r.variants_seen) }),
              el("td", { text: friendlyCollectError(r.error_message) || "—" }),
            ])
          );
        }
        table.appendChild(rtb);
        body.appendChild(table);
        const head = el("button", {
          type: "button",
          className: "job-brand-head",
          "aria-expanded": String(open),
        });
        head.append(
          el("strong", { text: `${open ? "▾" : "▸"} ${brand}` }),
          el("span", { className: "muted", text: `${t("成功", "OK")} ${okN}/${items.length}` }),
          el("span", { className: "muted", text: `${t("页数", "Pages")} ${pages}` }),
          el("span", { className: "muted", text: `${t("变体", "Variants")} ${variants}` })
        );
        if (failN) head.appendChild(el("span", { className: "pill bad", text: `${t("失败", "Failed")} ${failN}` }));
        if (deferN) head.appendChild(el("span", { className: "pill warn", text: `${t("延后", "Deferred")} ${deferN}` }));
        head.onclick = () => {
          const next = body.hidden;
          body.hidden = !next;
          setBrandExpanded(jobId, brand, next);
          head.setAttribute("aria-expanded", String(next));
          const strong = head.querySelector("strong");
          if (strong) strong.textContent = `${next ? "▾" : "▸"} ${brand}`;
        };
        host.appendChild(el("div", { className: "job-brand-group" }, [head, body]));
      }
      const failed = runs.some((r) => r.status === "failed" || r.status === "deferred");
      if (failed) {
        host.appendChild(
          el("button", {
            type: "button",
            className: "btn wide",
            text: t("仅补采失败站点", "Retry failed sites only"),
            onClick: async () => {
              await withWrite(async () => {
                try {
                  await api(`/api/jobs/${jobId}/retry-failed`, { method: "POST" }, "admin-write");
                  flash(t("已入队失败站点补采", "Queued retry for failed sites"), false);
                  render();
                } catch (e) {
                  flash(explainError(e));
                }
              });
            },
          })
        );
      }
    } catch (e) {
      if (e && e.name === "AbortError") return;
      host.appendChild(el("div", { className: "muted", text: explainError(e) }));
    }
  }

  async function renderJobs(panel) {
    const page = mountFrame(panel, { contentScroll: window.innerWidth >= 1024 ? "inner" : "none" });
    await renderCollectPolicyCard(page.toolbar, {
      api,
      flash,
      onSaved: () => {
        closeSideDrawer();
        render();
      },
    });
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
        ? `${t("下次采集（北京时间）", "Next collect (Beijing)")}：${formatDateTime(nextRun)}`
        : `${t("下次采集", "Next collect")}：${t("未调度", "not scheduled")}`,
    });
    const enqueue = el("div", { className: "row-actions jobs-enqueue" }, [
      el("button", {
        type: "button",
        className: "btn primary wide",
        text: t("入队采集", "Queue collect"),
        onClick: async () => {
          if (!state.projectId) return;
          await withWrite(async () => {
            try {
              await api(
                "/api/jobs",
                { method: "POST", body: JSON.stringify({ project_id: state.projectId, data_type: "price" }) },
                "admin-write"
              );
              flash(t("已入队采集", "Collect queued"), false);
              render();
            } catch (e) {
              flash(explainError(e));
            }
          });
        },
      }),
    ]);
    page.toolbar.append(schedLine, enqueue);

    const data = await api(`/api/jobs?project_id=${encodeURIComponent(state.projectId || "")}&limit=50`, undefined, "admin-list");
    const jobs = data.jobs || [];
    maybeStartJobsPoll(jobs);
    const showReason = jobs.some((j) => String(j.reason || "").trim());
    const table = el("table", { className: "jobs-table" });
    const headCells = [
      el("th", { className: "jobs-col-expand", text: "" }),
      el("th", { text: t("时间", "Time") }),
      el("th", { text: t("状态", "Status") }),
      el("th", { text: t("类型", "Type") }),
      el("th", { text: t("规模", "Scale") }),
      el("th", { text: t("耗时", "Duration") }),
      el("th", { className: "jobs-col-trigger", text: t("触发", "Trigger") }),
      el("th", { className: "jobs-col-actions", text: t("操作", "Actions") }),
    ];
    if (showReason) headCells.push(el("th", { text: t("原因", "Reason") }));
    table.appendChild(el("thead", {}, [el("tr", {}, headCells)]));
    const tb = el("tbody", {});
    const cards = el("div", { className: "jobs-cards" });
    const colCount = showReason ? 9 : 8;
    if (!jobs.length) {
      tb.appendChild(el("tr", {}, [el("td", { colSpan: String(colCount), className: "muted", text: t("暂无任务", "No jobs") })]));
      cards.appendChild(el("div", { className: "muted", text: t("暂无任务", "No jobs") }));
    }

    async function cancelJob(job) {
      const ok = await confirmDialog({
        title: t("取消任务", "Cancel job"),
        message: t("确认取消该采集任务？已完成的站点会保留。", "Cancel this collect job? Finished sites are kept."),
        confirmLabel: t("取消任务", "Cancel job"),
        cancelLabel: t("返回", "Back"),
        danger: true,
      });
      if (!ok) return;
      await withWrite(async () => {
        try {
          await api(`/api/jobs/${job.id}/cancel`, { method: "POST" }, "admin-write");
          flash(t("已提交取消", "Cancel requested"), false);
          render();
        } catch (e) {
          flash(explainError(e));
        }
      });
    }

    function cancelControl(job) {
      if (job.status === "cancelling") {
        return el("button", { type: "button", className: "btn wide", text: t("取消中…", "Cancelling…"), disabled: true });
      }
      if (job.status === "queued" || job.status === "running") {
        return el("button", {
          type: "button",
          className: "btn wide",
          text: t("取消", "Cancel"),
          onClick: (e) => {
            e.stopPropagation();
            cancelJob(job);
          },
        });
      }
      return el("span", { className: "muted", text: "—" });
    }

    async function expandTable(jobId, row, btn) {
      const existing = tb.querySelector("tr.job-detail-row");
      if (existing) existing.remove();
      tb.querySelectorAll("tr.job-row").forEach((r) => r.setAttribute("aria-expanded", "false"));
      if (state.expandedJobId === jobId && row.dataset.justToggled === "1") {
        state.expandedJobId = "";
        row.dataset.justToggled = "";
        return;
      }
      state.expandedJobId = jobId;
      row.setAttribute("aria-expanded", "true");
      const detailRow = el("tr", { className: "job-detail-row" });
      const cell = el("td", { colSpan: String(colCount), className: "job-site-runs", id: "job-site-runs" });
      detailRow.appendChild(cell);
      row.after(detailRow);
      await fillDetail(cell, jobId);
      if (btn) btn.focus();
      else row.focus();
    }

    for (const j of jobs) {
      const scope = parseScope(j);
      const expanded = state.expandedJobId === j.id;
      const expandBtn = el("button", {
        type: "button",
        className: "btn wide job-expand",
        text: expanded ? "▾" : "▸",
        title: t("展开站点明细", "Expand site details"),
        "aria-label": t("展开站点明细", "Expand site details"),
      });
      const tr = el("tr", {
        className: "job-row",
        tabIndex: "0",
        "aria-expanded": String(expanded),
        title: t("展开站点明细", "Expand site details"),
      });
      const cells = [
        expandBtn,
        formatDateTime(j.created_at),
        jobUnknown(j) ? statusText(j) : jobStatusBadge(j.status),
        typeLabel(j.data_type, scope),
        countsText(j),
        durationText(j),
        triggerLabel(scope),
        cancelControl(j),
      ];
      if (showReason) cells.push(String(j.reason || "").trim() || t("无说明", "No note"));
      cells.forEach((item, idx) => {
        const td = el("td", {
          className: idx === 6 ? "jobs-col-trigger" : idx === 0 ? "jobs-col-expand" : idx === 7 ? "jobs-col-actions" : "",
        });
        if (item instanceof Node) td.appendChild(item);
        else td.textContent = item;
        tr.appendChild(td);
      });
      tr.style.cursor = "pointer";
      const toggle = async () => {
        tr.dataset.justToggled = state.expandedJobId === j.id ? "1" : "";
        await expandTable(j.id, tr, expandBtn);
      };
      tr.onclick = (e) => {
        if (e.target.closest("button")) return;
        toggle();
      };
      expandBtn.onclick = (e) => {
        e.stopPropagation();
        toggle();
      };
      tr.onkeydown = (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          toggle();
        }
      };
      tb.appendChild(tr);

      const cardDetail = el("div", { className: "job-card-detail", hidden: state.expandedJobId !== j.id });
      const cardBtn = el("button", {
        type: "button",
        className: "btn wide",
        text: state.expandedJobId === j.id ? t("收起", "Collapse") : t("查看站点明细", "View site details"),
        onClick: async () => {
          if (!cardDetail.hidden) {
            state.expandedJobId = "";
            cardDetail.hidden = true;
            clear(cardDetail);
            cardBtn.textContent = t("查看站点明细", "View site details");
            return;
          }
          state.expandedJobId = j.id;
          cardDetail.hidden = false;
          cardBtn.textContent = t("收起", "Collapse");
          await fillDetail(cardDetail, j.id);
          cardBtn.focus();
        },
      });
      cards.appendChild(
        el("div", { className: "job-card" }, [
          el("div", {}, [
            jobUnknown(j) ? el("strong", { text: statusText(j) }) : jobStatusBadge(j.status),
            el("span", { className: "muted", text: ` · ${formatDateTime(j.created_at)}` }),
          ]),
          el("div", { className: "muted", text: `${typeLabel(j.data_type, scope)} · ${countsText(j)}` }),
          el("div", { className: "muted", text: `${t("耗时", "Duration")} ${durationText(j)} · ${t("触发", "Trigger")} ${triggerLabel(scope)}` }),
          showReason ? el("div", { className: "muted", text: String(j.reason || "").trim() || t("无说明", "No note") }) : null,
          el("div", { className: "row-actions" }, [cardBtn, cancelControl(j)]),
          cardDetail,
        ])
      );
    }
    table.appendChild(tb);

    const wrap = el("div", { className: "table-wrap jobs-table-wrap jobs-list-wrap" }, [table]);
    makeStickyList(wrap);
    const jobsCard = el("div", { className: "admin-jobs-card" }, [wrap, cards]);
    page.content.appendChild(jobsCard);
    if (window.innerWidth >= 1024) page.setScrollRoot(wrap);

    if (state.expandedJobId) {
      const row = [...tb.querySelectorAll("tr.job-row")].find((r) => r.querySelector(".job-expand") && jobs.find((j) => j.id === state.expandedJobId));
      const idx = jobs.findIndex((j) => j.id === state.expandedJobId);
      const target = tb.querySelectorAll("tr.job-row")[idx];
      if (target && window.innerWidth >= 1024) {
        await expandTable(state.expandedJobId, target, target.querySelector(".job-expand"));
      }
      const card = cards.querySelectorAll(".job-card")[idx];
      if (card && window.innerWidth < 1024) {
        const detail = card.querySelector(".job-card-detail");
        if (detail) {
          detail.hidden = false;
          await fillDetail(detail, state.expandedJobId);
        }
      }
      void row;
    }
    wrap.scrollTop = state.jobsScrollTop || 0;
    maybeJobsDegrade();
  }

  persistUrl({ replace: true });
  setTabs();
  await render();

  const onPop = () => {
    const next = readAdminState();
    state.tab = next.tab;
    if (next.projectId) state.projectId = next.projectId;
    state.siteQ = next.siteQ;
    state.siteFilter = next.siteFilter;
    state.siteBrand = next.siteBrand;
    setTabs();
    render();
  };
  window.addEventListener("popstate", onPop);

  return {
    refresh: () => render(),
    applyLocale() {
      applyTabLabels();
      const focusId = document.activeElement && document.activeElement.id;
      const q = state.siteQ;
      render().then(() => {
        if (state.tab === "sites") {
          const search = document.getElementById("sites-table-search");
          if (search && q) search.value = q;
          if (focusId === "sites-table-search" && search) search.focus();
        }
      });
    },
    setProjectId(id) {
      state.projectId = id;
      persistUrl({ replace: true });
      render();
    },
    destroy() {
      window.removeEventListener("popstate", onPop);
      stopJobsPoll();
      clearJobsDegrade();
    },
  };
}

function mountBootError(message, onRetry) {
  const viewRoot = document.getElementById("view-root") || document.body;
  viewRoot.innerHTML = "";
  const host = document.createElement("div");
  host.className = "admin-boot-error";
  viewRoot.appendChild(host);
  renderStateBanner(host, {
    status: "error",
    message,
    onRetry,
    retryLabel: t("重试", "Retry"),
  });
}

let standaloneLayoutBound = false;
let standaloneAdminApi = null;
let standaloneTopbarApi = null;
let standaloneBack = null;
let standaloneHealthName = "Ecommerce Center";
let standaloneHealth = null;
function refreshStandaloneHealthName() {
  const locale = document.documentElement.lang === "en" ? "en" : "zh";
  const names = standaloneHealth && standaloneHealth.names ? standaloneHealth.names : {};
  standaloneHealthName = names[locale] || (standaloneHealth && standaloneHealth.display_name) || standaloneHealthName;
}

function applyStandaloneLocale() {
  if (standaloneBack) {
    standaloneBack.title = t("返回看板", "Back to board");
    standaloneBack.setAttribute("aria-label", t("返回看板", "Back to board"));
  }
  if (standaloneTopbarApi && standaloneTopbarApi.applyLabels) standaloneTopbarApi.applyLabels();
  if (standaloneTopbarApi && standaloneTopbarApi.setSubtitle) {
    standaloneTopbarApi.setSubtitle(
      document.documentElement.lang === "en" ? "Competitor price monitoring" : "竞品价格监控"
    );
  }
  if (standaloneAdminApi && standaloneAdminApi.applyLocale) standaloneAdminApi.applyLocale();
  refreshStandaloneHealthName();
  const brand = document.querySelector(".oh-topbar__brand");
  if (brand) brand.textContent = standaloneHealthName;
  document.title = `${t("管理后台", "Admin")} · ${standaloneHealthName}`;
}

function embedAdminMode() {
  try {
    return new URLSearchParams(location.search).get("embed") === "admin";
  } catch {
    return false;
  }
}

let embedPreferenceBound = false;

function listenEmbedPreferences(applyTheme, applyLocale) {
  if (embedPreferenceBound) return;
  embedPreferenceBound = true;
  window.addEventListener("message", (event) => {
    const data = event.data || {};
    if (data.source !== "platform-preference") return;
    if (data.key === "platform-theme" && ["light", "dark", "system"].includes(data.value)) {
      applyTheme(data.value, { notify: false });
    }
    if (data.key === "platform-locale" && (data.value === "zh" || data.value === "en")) {
      applyLocale(data.value, { notify: false });
      applyStandaloneLocale();
    }
  });
}

async function bootStandalone() {
  const { mountOhTopbar, readLocale, applyTheme, applyLocale } = await import("/web/vendor/oh/topbar.js");
  const embedAdmin = embedAdminMode();
  try {
    const locale = readLocale();
    document.documentElement.lang = locale === "en" ? "en" : "zh-CN";
  } catch {
    document.documentElement.lang = "zh-CN";
  }
  const DESKTOP_MIN = 1024;
  function applyLayout() {
    document.body.dataset.layout = window.innerWidth >= DESKTOP_MIN ? "viewport-fit" : "scroll";
  }
  applyLayout();
  if (!standaloneLayoutBound) {
    window.addEventListener("resize", applyLayout);
    standaloneLayoutBound = true;
  }
  const params = new URLSearchParams(location.search);
  let projectId = params.get("project_id") || localStorage.getItem("si_project_id") || "";

  const back = document.createElement("a");
  back.className = "oh-icon-btn";
  back.id = "hop-board";
  back.href = `/web/shell/?view=board&project_id=${encodeURIComponent(projectId || "")}`;
  back.title = t("返回看板", "Back to board");
  back.setAttribute("aria-label", t("返回看板", "Back to board"));
  back.textContent = "←";
  standaloneBack = back;

  standaloneAdminApi = null;
  const topbarRoot = document.getElementById("oh-topbar-root");
  let changelogEntries = [];
  try {
    changelogEntries = (await fetchJsonTimeout("/web/changelog.json")).entries || [];
  } catch {
    changelogEntries = [];
  }
  const changelogOpts = {
    entries: changelogEntries,
    seenKey: "oh-changelog-seen:shop-intel",
    version: (changelogEntries[0] && (changelogEntries[0].version || changelogEntries[0].date)) || "",
  };
  if (embedAdmin) {
    document.body.dataset.embed = "admin";
    if (topbarRoot) topbarRoot.hidden = true;
    listenEmbedPreferences(applyTheme, applyLocale);
  } else {
    standaloneTopbarApi = mountOhTopbar(topbarRoot, {
      brandText: standaloneHealthName,
      mode: "standalone",
      openAs: "standalone",
      view: "admin",
      showViewSeg: window.parent === window,
      changelog: changelogOpts,
      leftExtra: back,
      navigateAdmin: false,
      onViewChange: (v) => {
        if (v === "board") {
          location.href = `/web/shell/?view=board&project_id=${encodeURIComponent(projectId || "")}`;
        }
      },
      onRefresh: () => standaloneAdminApi && standaloneAdminApi.refresh(),
      onLocaleChange: () => applyStandaloneLocale(),
    });
  }

  const viewRoot = document.getElementById("view-root");
  viewRoot.innerHTML = "";
  const loadingHost = document.createElement("div");
  loadingHost.className = "admin-boot-error";
  viewRoot.appendChild(loadingHost);
  renderStateBanner(loadingHost, { status: "loading", message: t("加载中…", "Loading…") });

  let health;
  let projects;
  try {
    health = await fetchJsonTimeout("/api/health");
    projects = (await fetchJsonTimeout("/api/projects")).projects || [];
  } catch (e) {
    mountBootError(explainError(e), () => bootStandalone());
    return;
  }
  standaloneHealth = health;
  refreshStandaloneHealthName();
  if (!projectId && projects[0]) projectId = projects[0].id;

  let projectList = (projects || []).map((row) => ({
    id: String(row.id || ""),
    name: String(row.name || row.id || ""),
  })).filter((row) => row.id);

  function syncStandaloneProjects(rows, id) {
    projectList = rows;
    projectId = id;
    if (!embedAdmin && standaloneTopbarApi && standaloneTopbarApi.setProjects) {
      standaloneTopbarApi = standaloneTopbarApi.setProjects(projectList, projectId);
    }
  }

  if (!embedAdmin) {
    standaloneTopbarApi = mountOhTopbar(topbarRoot, {
      brandText: standaloneHealthName,
      subtitle: document.documentElement.lang === "en" ? "Competitor price monitoring" : "竞品价格监控",
      mode: "standalone",
      openAs: "standalone",
      view: "admin",
      showViewSeg: window.parent === window,
      changelog: changelogOpts,
      projects: projectList,
      projectId,
      leftExtra: back,
      navigateAdmin: false,
      onProjectChange: (id) => {
        projectId = id;
        localStorage.setItem("si_project_id", projectId);
        back.href = `/web/shell/?view=board&project_id=${encodeURIComponent(projectId || "")}`;
        const current = readAdminState();
        writeAdminState({ ...current, projectId }, { replace: true });
        standaloneAdminApi && standaloneAdminApi.setProjectId(projectId);
      },
      onViewChange: (v) => {
        if (v === "board") {
          location.href = `/web/shell/?view=board&project_id=${encodeURIComponent(projectId || "")}`;
        }
      },
      onRefresh: () => standaloneAdminApi && standaloneAdminApi.refresh(),
      onLocaleChange: () => applyStandaloneLocale(),
    });
  }

  standaloneAdminApi = await mountAdmin(document.getElementById("view-root"), {
    projectId,
    host: "app",
    onProjectChange: (id, created) => {
      projectId = id;
      const applyId = () => {
        back.href = `/web/shell/?view=board&project_id=${encodeURIComponent(id || "")}`;
      };
      if (created && created.refreshProjects) {
        fetchJsonTimeout("/api/projects")
          .then((data) => {
            const rows = (data.projects || [])
              .map((row) => ({ id: String(row.id || ""), name: String(row.name || row.id || "") }))
              .filter((row) => row.id);
            syncStandaloneProjects(rows, id);
            applyId();
          })
          .catch(() => applyId());
        return;
      }
      if (created && created.id && !projectList.some((row) => row.id === created.id)) {
        syncStandaloneProjects(
          [...projectList, { id: created.id, name: created.name || created.id }],
          id
        );
      } else {
        syncStandaloneProjects(projectList, id);
      }
      applyId();
    },
  });
  document.title = `${t("管理后台", "Admin")} · ${standaloneHealthName}`;
}

const isAdminPage =
  /\/web\/admin\/?$/.test(location.pathname) || document.body?.dataset?.page === "admin";
if (isAdminPage) {
  bootStandalone().catch(async (e) => {
    await mountOhTopbarSafe();
    mountBootError(explainError(e), () => bootStandalone());
  });
}

async function mountOhTopbarSafe() {
  if (embedAdminMode()) return;
  try {
    const { mountOhTopbar } = await import("/web/vendor/oh/topbar.js");
    mountOhTopbar(document.getElementById("oh-topbar-root"), {
      brandText: t("管理后台", "Admin"),
      mode: "standalone",
      openAs: "standalone",
      view: "admin",
      navigateAdmin: false,
    });
  } catch {
    /* ignore */
  }
}
