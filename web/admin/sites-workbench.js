import { clear, el } from "../vendor/oh-admin-kit/dom.js";
import { formatDateTime } from "../shared/format.js";
import { bindScrollRoot } from "../vendor/oh-admin-kit/page-frame.js";
import { probeBadge } from "./components/status-badge.js";
import { bindDrawerValidation, closeSideDrawer, openSideDrawer } from "../vendor/oh-admin-kit/side-drawer.js";
import { confirmDialog } from "../vendor/oh-admin-kit/confirm-dialog.js";
import "../vendor/oh/pagination-bar.js";
import { renderPagination } from "../vendor/oh-admin-kit/pagination.js";
import { bindTableSelection, renderRowActions } from "../vendor/oh-admin-kit/table.js";
import { makeStickyList } from "./components/sticky-list.js";
import { explainError, friendlyCollectError, t } from "./admin-i18n.js";
import { fetchProjectSites, invalidateSites } from "../shared/sites-cache.js";

/**
 * Progressive sites workbench: dense table >=1024;
 * search and filters stay mounted; only the list repaints.
 */
export function renderSitesWorkbench(
  panel,
  {
    projectId,
    api,
    flash,
    onBusy,
    initialQ = "",
    initialFilter = "all",
    initialBrand = "",
    onStateChange,
  } = {}
) {
  const st = {
    sites: [],
    filter: initialFilter || "all",
    q: initialQ || "",
    selected: new Set(),
    discoverOpen: false,
    candidates: [],
    drawer: null,
    brand: initialBrand || "",
    root: "",
    busy: false,
    composing: false,
    loaded: false,
    loadError: null,
    loadGen: 0,
    pageLimit: 60,
    pageOffset: 0,
  };

  function emitState() {
    if (onStateChange) onStateChange({ q: st.q, filter: st.filter, brand: st.brand });
  }

  const root = el("div", { className: "sites-workbench" });
  const listsHost = el("div", { className: "sites-lists" });
  panel.appendChild(root);

  function setBusy(v) {
    st.busy = v;
    if (onBusy) onBusy(v);
  }

  function clearSelection() {
    st.selected.clear();
  }

  function todayLabel(status) {
    if (status === "ok") return t("成功", "OK");
    if (status === "failed") return t("失败", "Failed");
    if (status === "deferred") return t("延后", "Deferred");
    if (status === "inventory") return t("有当日落库", "Stored today");
    return t("未采", "Not collected");
  }

  function todayBadge(status, site) {
    const label = todayLabel(status);
    const badge =
      status === "ok"
        ? el("span", { className: "pill ok", text: label })
        : status === "failed"
          ? el("span", { className: "pill bad", text: label })
          : status === "deferred" || status === "inventory"
            ? el("span", { className: "pill warn", text: label })
            : el("span", { className: "pill", text: label });
    const reason = friendlyCollectError(site && site.last_error);
    if ((status === "failed" || status === "deferred") && reason) {
      return el("span", {}, [badge, el("span", { className: "sites-fail-reason", text: reason, title: reason })]);
    }
    return badge;
  }

  function lastCollectHint(site) {
    if (site.last_success_at) return t("逐站采集成功", "Per-site collect succeeded");
    if (site.last_inventory_at) {
      const day = site.last_inventory_date || "";
      if (site.today_collect_status === "inventory" || site.today_collect_source === "inventory_evidence") {
        return t("有当日落库，不是逐站成功", "Inventory stored today; not a per-site success");
      }
      return t(
        `${day} 落库，非今日成功，非逐站成功`,
        `${day} inventory stored; not today's success and not a per-site success`
      );
    }
    return "";
  }

  function lastCollectText(site) {
    if (site.last_success_at) return formatDateTime(site.last_success_at);
    if (site.last_inventory_at) return formatDateTime(site.last_inventory_at);
    return "—";
  }

  function lastCollectNode(site) {
    const hint = lastCollectHint(site);
    return el("span", {
      className: "sites-col-last",
      text: lastCollectText(site),
      title: hint || null,
    });
  }

  function filteredSites() {
    const q = (st.q || "").trim().toLowerCase();
    return st.sites.filter((s) => {
      const ps = s.probe_status || "pending";
      if (st.filter === "pass" && ps !== "pass") return false;
      if (st.filter === "fail" && ps !== "fail") return false;
      if (st.filter === "pending" && ps && ps !== "pending") return false;
      if (st.filter === "enabled" && !s.enabled) return false;
      if (st.filter === "disabled" && s.enabled) return false;
      if (st.brand) {
        const b = (st.brand || "").trim().toLowerCase();
        if (b && String(s.brand || "").toLowerCase() !== b && !String(s.brand || "").toLowerCase().includes(b)) {
          return false;
        }
      }
      if (q) {
        const hay = `${s.brand || ""} ${s.base_url || ""} ${s.region || ""} ${s.id || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  function pagedSites() {
    const rows = filteredSites();
    if (st.pageOffset >= rows.length) st.pageOffset = 0;
    return {
      all: rows,
      page: rows.slice(st.pageOffset, st.pageOffset + st.pageLimit),
    };
  }

  function siteUrlOk(value) {
    try {
      const url = new URL(String(value || "").trim());
      return url.protocol === "http:" || url.protocol === "https:";
    } catch {
      return false;
    }
  }

  function currencyOk(value) {
    const raw = String(value || "").trim();
    return !raw || /^[A-Za-z]{3}$/.test(raw);
  }

  async function reloadAfterWrite() {
    invalidateSites(projectId);
    await reload({ force: true });
  }

  function field(label, control) {
    return el("label", { className: "field" }, [el("span", { text: label }), control]);
  }

  function openEditSite(site) {
    const brand = el("input", { id: "site-edit-brand", value: site.brand || "" });
    const region = el("input", { id: "site-edit-region", value: site.region || "" });
    const url = el("input", { id: "site-edit-url", value: site.base_url || "" });
    const form = el("input", { id: "site-edit-form", value: site.form || "独立域" });
    const currency = el("input", { id: "site-edit-currency", value: site.currency || "" });
    const drawer = openSideDrawer({
      title: t("编辑站点", "Edit site"),
      closeLabel: t("关闭", "Close"),
      body: [
        field(t("品牌", "Brand"), brand),
        field(t("区域", "Region"), region),
        field("URL", url),
        field(t("表单", "Form"), form),
        field(t("币种", "Currency"), currency),
      ],
      footer: [
        el("button", {
          type: "button",
          className: "btn wide",
          text: t("取消", "Cancel"),
          onClick: () => closeSideDrawer({ force: true }),
        }),
        el("button", {
          type: "button",
          className: "btn primary wide",
          text: t("保存", "Save"),
          onClick: async () => {
            if (st.busy) return;
            if (!drawer.check()) return;
            if (!siteUrlOk(url.value)) {
              flash(t("URL 必须是 http 或 https 地址", "URL must be an http or https address"));
              return;
            }
            if (!currencyOk(currency.value)) {
              flash(t("币种须为 3 位字母，例如 USD", "Currency must be a 3-letter code, e.g. USD"));
              return;
            }
            setBusy(true);
            try {
              await api(`/api/projects/${projectId}/sites/${site.id}`, {
                method: "PATCH",
                body: JSON.stringify({
                  brand: brand.value.trim(),
                  region: region.value.trim() || null,
                  base_url: url.value.trim(),
                  form: form.value.trim() || "独立域",
                  currency: currency.value.trim() ? currency.value.trim().toUpperCase() : null,
                }),
              });
              flash(t("已保存站点", "Site saved"), false);
              closeSideDrawer({ force: true });
              await reloadAfterWrite();
            } catch (e) {
              flash(explainError(e));
            } finally {
              setBusy(false);
            }
          },
        }),
      ],
    });
    drawer.check = bindDrawerValidation(drawer.panel, [
      { field: "#site-edit-brand", required: true, message: t("请填写品牌", "Brand is required") },
      { field: "#site-edit-url", required: true, message: t("请填写 URL", "URL is required") },
    ]);
  }

  async function toggleSiteEnabled(site) {
    if (st.busy) return;
    if (!site.enabled && (site.probe_status || "pending") !== "pass") {
      flash(t("仅探测通过的站点可启用", "Only sites that passed probe can be enabled"));
      return;
    }
    setBusy(true);
    try {
      await api(`/api/projects/${projectId}/sites/${site.id}`, {
        method: "PATCH",
        body: JSON.stringify({ enabled: !site.enabled }),
      });
      flash(site.enabled ? t("已停用站点", "Site disabled") : t("已启用站点", "Site enabled"), false);
      await reloadAfterWrite();
    } catch (e) {
      flash(explainError(e));
    } finally {
      setBusy(false);
    }
  }

  async function deleteSite(site) {
    const ok = await confirmDialog({
      title: t("删除站点", "Delete site"),
      message: t(`确认删除站点「${site.brand || site.base_url}」及其数据？`, `Delete site “${site.brand || site.base_url}” and its data?`),
      confirmLabel: t("删除", "Delete"),
      cancelLabel: t("取消", "Cancel"),
      danger: true,
    });
    if (!ok || st.busy) return;
    setBusy(true);
    try {
      await api(`/api/projects/${projectId}/sites/${site.id}`, { method: "DELETE" });
      flash(t("已删除站点", "Site deleted"), false);
      await reloadAfterWrite();
    } catch (e) {
      flash(explainError(e));
    } finally {
      setBusy(false);
    }
  }

  async function reload({ force = false } = {}) {
    const gen = ++st.loadGen;
    st.loadError = null;
    try {
      const sites = await fetchProjectSites(projectId, { force });
      if (gen !== st.loadGen) return;
      st.sites = sites;
      st.loaded = true;
      const ids = new Set(st.sites.map((s) => s.id));
      for (const id of [...st.selected]) {
        if (!ids.has(id)) st.selected.delete(id);
      }
      paintLists();
      paintSegCounts();
      paintMobileTools();
      paintSticky();
    } catch (e) {
      if (gen !== st.loadGen) return;
      if (e && e.name === "AbortError") return;
      st.loadError = explainError(e);
      st.loaded = false;
      paintLists();
      paintSegCounts();
    }
  }

  function segCounts() {
    const c = { all: st.sites.length, pass: 0, fail: 0, pending: 0, enabled: 0, disabled: 0 };
    for (const s of st.sites) {
      const ps = s.probe_status || "pending";
      if (ps === "pass") c.pass += 1;
      else if (ps === "fail") c.fail += 1;
      else c.pending += 1;
      if (s.enabled) c.enabled += 1;
      else c.disabled += 1;
    }
    return c;
  }

  function paintChrome() {
    clear(root);
    root.append(paintQuickBar(), paintSegFilters(), listsHost, paintMobileTools(), el("div", { className: "sites-sticky-host" }));
  }

  function paintLists() {
    clear(listsHost);
    if (st.loadError) {
      const host = el("div", { className: "state-banner-host" });
      listsHost.appendChild(host);
      host.appendChild(
        el("div", { className: "state-banner error" }, [
          el("span", { text: st.loadError }),
          el("button", {
            type: "button",
            className: "btn wide",
            text: t("重试", "Retry"),
            onClick: () => reload({ force: true }),
          }),
        ])
      );
      return;
    }
    if (!st.loaded) {
      const skeleton = el("div", { className: "sites-skeleton", "aria-busy": "true", "aria-label": t("加载中…", "Loading…") });
      for (let i = 0; i < 8; i += 1) skeleton.appendChild(el("div", { className: "sites-skeleton-row" }));
      listsHost.appendChild(skeleton);
      return;
    }
    const wrap = makeStickyList(paintTable());
    bindScrollRoot(wrap);
    const pager = el("div", { className: "pager-host sites-pager" });
    const { all } = pagedSites();
    renderPagination(pager, {
      total: all.length,
      limit: st.pageLimit,
      offset: st.pageOffset,
      sizes: [50, 60, 100],
      locale: document.documentElement.lang === "en" ? "en" : "zh",
      onChange: ({ limit, offset }) => {
        if (limit) st.pageLimit = limit;
        if (offset != null) st.pageOffset = offset;
        paintLists();
        paintSticky();
      },
    });
    listsHost.append(wrap, pager, paintCards());
  }

  function paintSticky() {
    const host = root.querySelector(".sites-sticky-host");
    if (!host) return;
    clear(host);
    if (st.selected.size > 0) host.appendChild(paintStickyBar());
  }

  function paintSegCounts() {
    const counts = segCounts();
    root.querySelectorAll(".sites-seg [data-filter]").forEach((btn) => {
      const v = btn.dataset.filter;
      const label = btn.dataset.label || "";
      const n = st.loaded ? counts[v] ?? 0 : "—";
      btn.textContent = `${label} (${n})`;
      btn.setAttribute("aria-pressed", String(st.filter === v));
    });
  }

  function paintQuickBar() {
    const brandIn = el("input", {
      type: "text",
      placeholder: t("品牌名", "Brand"),
      value: st.brand,
      "aria-label": t("品牌名", "Brand"),
      onInput: (e) => {
        st.brand = e.target.value;
        emitState();
      },
    });
    const rootIn = el("input", {
      type: "text",
      placeholder: t("根域名", "Root domain"),
      value: st.root,
      "aria-label": t("根域名", "Root domain"),
      onInput: (e) => {
        st.root = e.target.value;
      },
    });
    return el("div", { className: "sites-quickbar" }, [
      brandIn,
      rootIn,
      el("button", {
        type: "button",
        className: "btn primary wide",
        text: t("识别旗下站点", "Discover sites"),
        disabled: st.busy,
        onClick: async () => {
          const brand = st.brand.trim();
          const domain = st.root.trim();
          if (!domain) {
            flash(t("请填写根域名", "Enter a root domain"));
            return;
          }
          setBusy(true);
          try {
            const res = await api(`/api/projects/${projectId}/sites/discover`, {
              method: "POST",
              body: JSON.stringify({ brand, root_domain: domain }),
            });
            st.candidates = res.candidates || [];
            st.discoverOpen = true;
            openDiscoverDrawer();
            flash(t(`发现 ${st.candidates.length} 个候选`, `Found ${st.candidates.length} candidates`), false);
          } finally {
            setBusy(false);
          }
        },
      }),
      el("button", {
        type: "button",
        className: "btn wide",
        text: t("+ 批量粘贴 / 手工添加", "+ Paste / add site"),
        onClick: () => {
          st.drawer = "paste";
          openPasteDrawer();
        },
      }),
      el("button", {
        type: "button",
        className: "btn wide",
        id: "sites-retry-failed",
        text: t("补采失败站点", "Retry failed sites"),
        onClick: async () => {
          const ids = st.sites
            .filter((s) => s.today_collect_status === "failed" || s.today_collect_status === "deferred")
            .map((s) => s.id);
          if (!ids.length) {
            flash(t("当前没有失败站点", "No failed sites right now"));
            return;
          }
          setBusy(true);
          try {
            await api("/api/jobs", {
              method: "POST",
              body: JSON.stringify({ project_id: projectId, data_type: "price", site_ids: ids }),
            });
            flash(t(`已入队补采 ${ids.length} 站`, `Queued retry for ${ids.length} sites`), false);
          } catch (e) {
            flash(explainError(e));
          } finally {
            setBusy(false);
          }
        },
      }),
      el("button", {
        type: "button",
        className: "btn wide",
        text: t("导出清单", "Export list"),
        onClick: async () => {
          const data = await api(`/api/projects/${projectId}/sites/export`);
          const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
          const a = document.createElement("a");
          a.href = URL.createObjectURL(blob);
          a.download = `${projectId}-sites.json`;
          a.click();
          URL.revokeObjectURL(a.href);
        },
      }),
      el("button", {
        type: "button",
        className: "btn wide",
        text: t("导入清单", "Import list"),
        onClick: () => {
          const input = el("input", { type: "file", accept: "application/json" });
          input.onchange = async () => {
            const file = input.files && input.files[0];
            if (!file) return;
            const text = await file.text();
            const body = JSON.parse(text);
            const res = await api(`/api/projects/${projectId}/sites/import`, {
              method: "POST",
              body: JSON.stringify(body),
            });
            flash(
              t(
                `导入完成：新增 ${res.inserted} · 更新 ${res.updated} · 未变 ${res.unchanged} · 跳过 ${res.skipped}`,
                `Import done: added ${res.inserted} · updated ${res.updated} · unchanged ${res.unchanged} · skipped ${res.skipped}`
              ),
              false
            );
            await reloadAfterWrite();
          };
          input.click();
        },
      }),
    ]);
  }

  function paintMobileTools() {
    let host = root.querySelector(".sites-mobile-tools");
    const brands = [...new Set(st.sites.map((s) => s.brand).filter(Boolean))].sort();
    const sel = el("select", {
      "aria-label": t("品牌筛选", "Brand filter"),
      onChange: (e) => {
        st.brand = e.target.value || "";
        st.pageOffset = 0;
        emitState();
        paintLists();
        paintSticky();
      },
    });
    sel.appendChild(el("option", { value: "", text: t("全部品牌", "All brands") }));
    for (const b of brands) {
      const opt = el("option", { value: b, text: b });
      if (b === st.brand) opt.selected = true;
      sel.appendChild(opt);
    }
    const next = el("div", { className: "sites-mobile-tools" }, [
      sel,
      el("button", {
        type: "button",
        className: "btn wide",
        text: t("回到顶部", "Back to top"),
        onClick: () => window.scrollTo({ top: 0, behavior: "smooth" }),
      }),
    ]);
    if (host) host.replaceWith(next);
    return next;
  }

  function openDiscoverDrawer() {
    openSideDrawer({
      title: t("识别旗下站点候选", "Discovered site candidates"),
      closeLabel: t("关闭", "Close"),
      body: [paintDiscoverPanel()],
      onClose: () => {
        st.discoverOpen = false;
      },
    });
  }

  function openPasteDrawer() {
    if (st.drawer !== "manual") st.drawer = "paste";
    openSideDrawer({
      title: t("添加站点", "Add sites"),
      closeLabel: t("关闭", "Close"),
      body: [paintDrawerBody()],
      onClose: () => {
        st.drawer = null;
      },
    });
  }

  function paintDiscoverPanel() {
    const rows = st.candidates.map((c) => {
      const disabled = !!c.already_in_project;
      const cb = el("input", {
        type: "checkbox",
        disabled,
        checked: !disabled,
      });
      cb.dataset.url = c.url;
      cb.dataset.form = c.form || "独立域";
      cb.dataset.region = c.region || "";
      cb.dataset.currency = c.currency || "";
      return el("label", { className: "cand-row" + (disabled ? " muted" : "") }, [
        cb,
        el("span", { text: c.url }),
        el("span", { className: "pill", text: c.form || "—" }),
        disabled ? el("span", { className: "pill", text: t("已在项目", "Already in project") }) : null,
      ].filter(Boolean));
    });
    const list = el("div", { className: "cand-list" }, rows.length ? rows : [el("div", { className: "muted", text: t("无候选", "No candidates") })]);
    return el("div", { className: "discover-panel card" }, [
      el("div", { className: "discover-head" }, [el("strong", { text: t("候选站点", "Candidates") })]),
      list,
      el("div", { className: "row-actions" }, [
        el("button", {
          type: "button",
          className: "btn primary wide",
          text: t("批量加入", "Add selected"),
          disabled: st.busy,
          onClick: () => addSelectedCandidates(false),
        }),
        el("button", {
          type: "button",
          className: "btn wide",
          text: t("加入并后台探测", "Add and probe"),
          disabled: st.busy,
          onClick: () => addSelectedCandidates(true),
        }),
      ]),
    ]);
  }

  async function addSelectedCandidates(andProbe) {
    const boxes = document.querySelectorAll(".cand-list input[type=checkbox]:checked:not(:disabled)");
    const sites = [...boxes].map((b) => ({
      brand: st.brand.trim() || "Unknown",
      base_url: b.dataset.url,
      region: b.dataset.region || null,
      form: b.dataset.form || "独立域",
      currency: b.dataset.currency || null,
      enabled: false,
    }));
    if (!sites.length) {
      flash(t("未勾选新候选", "No new candidates selected"));
      return;
    }
    setBusy(true);
    try {
      const res = await api(`/api/projects/${projectId}/sites/batch`, {
        method: "POST",
        body: JSON.stringify({ brand: st.brand.trim() || "Unknown", sites }),
      });
      const ids = (res.sites || []).map((s) => s.id).filter(Boolean);
      flash(t(`已加入 ${ids.length} 站`, `Added ${ids.length} sites`), false);
      if (andProbe && ids.length) {
        await api("/api/jobs", {
          method: "POST",
          body: JSON.stringify({ project_id: projectId, data_type: "probe", site_ids: ids }),
        });
        flash(t(`已加入 ${ids.length} 站并入队探测`, `Added ${ids.length} sites and queued probe`), false);
      }
      closeSideDrawer();
      await reloadAfterWrite();
    } finally {
      setBusy(false);
    }
  }

  function paintSegFilters() {
    const counts = segCounts();
    const segs = [
      ["all", t("全部", "All")],
      ["pass", t("通过", "Passed")],
      ["fail", t("失败", "Failed")],
      ["pending", t("待探测", "Pending")],
      ["enabled", t("已启用", "Enabled")],
      ["disabled", t("已停用", "Disabled")],
    ];
    const search = el("input", {
      type: "search",
      id: "sites-table-search",
      className: "sites-table-search",
      placeholder: t("搜索品牌 / 域名 / 国家", "Search brand / domain / region"),
      value: st.q || "",
      "aria-label": t("搜索站点表", "Search sites"),
    });
    search.addEventListener("compositionstart", () => {
      st.composing = true;
    });
    search.addEventListener("compositionend", (e) => {
      st.composing = false;
      st.q = e.target.value || "";
      st.pageOffset = 0;
      emitState();
      paintLists();
      paintSticky();
    });
    search.addEventListener("input", (e) => {
      st.q = e.target.value || "";
      st.pageOffset = 0;
      emitState();
      if (st.composing) return;
      paintLists();
      paintSticky();
    });
    return el("div", { className: "sites-seg-row" }, [
      search,
      el(
        "div",
        { className: "sites-seg chrome-seg" },
        segs.map(([v, label]) =>
          el("button", {
            type: "button",
            className: "btn wide",
            dataset: { filter: v, label },
            text: `${label} (${st.loaded ? counts[v] ?? 0 : "—"})`,
            "aria-pressed": String(st.filter === v),
            onClick: () => {
              st.filter = v;
              st.pageOffset = 0;
              clearSelection();
              emitState();
              paintSegCounts();
              paintLists();
              paintSticky();
            },
          })
        )
      ),
    ]);
  }

  function paintTable() {
    const { page: rows } = pagedSites();
    const thead = el("thead", {}, [
      el("tr", {}, [
        el("th", {}, [
          el("input", {
            type: "checkbox",
            title: t("全选当前页", "Select current page"),
            "aria-label": t("全选当前页", "Select current page"),
            checked: rows.length > 0 && rows.every((s) => st.selected.has(s.id)),
            onChange: (e) => {
              if (e.target.checked) rows.forEach((s) => st.selected.add(s.id));
              else rows.forEach((s) => st.selected.delete(s.id));
              paintLists();
              paintSticky();
            },
          }),
        ]),
        el("th", { className: "sites-col-brand", text: t("品牌", "Brand") }),
        el("th", { className: "sites-col-region", text: t("区域", "Region") }),
        el("th", { className: "sites-col-url", text: "URL" }),
        el("th", { className: "sites-col-probe", text: t("探测", "Probe") }),
        el("th", { className: "sites-col-enabled", text: t("启用", "Enabled") }),
        el("th", { className: "sites-col-variants", text: t("变体", "Variants") }),
        el("th", { className: "sites-col-last", text: t("最近成功采集", "Last collect") }),
        el("th", { className: "sites-col-today", text: t("今日", "Today") }),
        el("th", { className: "sites-col-actions", text: t("操作", "Actions") }),
      ]),
    ]);
    const tb = el("tbody", {});
    for (const s of rows) {
      const ps = s.probe_status || "pending";
      tb.appendChild(
        el("tr", {}, [
          el("td", {}, [
            el("input", {
              type: "checkbox",
              checked: st.selected.has(s.id),
              onChange: (e) => {
                if (e.target.checked) st.selected.add(s.id);
                else st.selected.delete(s.id);
                paintLists();
                paintSticky();
              },
            }),
          ]),
          el("td", { className: "sites-col-brand", text: s.brand || "—" }),
          el("td", { className: "sites-col-region", text: s.region || "—" }),
          el("td", { className: "url-cell sites-col-url", text: s.base_url }),
          el("td", { className: "sites-col-probe" }, [probeBadge(ps)]),
          el("td", { className: "sites-col-enabled", text: s.enabled ? t("启用", "On") : t("停用", "Off") }),
          el("td", { className: "sites-col-variants", text: String(s.variant_count ?? 0) }),
          el("td", { className: "sites-col-last" }, [lastCollectNode(s)]),
          el("td", { className: "sites-col-today" }, [todayBadge(s.today_collect_status, s)]),
          el("td", { className: "row-actions tight sites-col-actions" }, [
            renderRowActions({
              editLabel: t("编辑", "Edit"),
              moreLabel: "⋯",
              deleteLabel: t("删除", "Delete"),
              onEdit: () => openEditSite(s),
              onDelete: () => deleteSite(s),
              items: [
                {
                  label: t("探测", "Probe"),
                  onClick: async () => {
                    setBusy(true);
                    try {
                      await api(`/api/projects/${projectId}/sites/${s.id}/probe`, { method: "POST" });
                      flash(t("探测完成", "Probe finished"), false);
                      await reloadAfterWrite();
                    } finally {
                      setBusy(false);
                    }
                  },
                },
                {
                  label: s.enabled ? t("停用", "Disable") : t("启用", "Enable"),
                  onClick: () => toggleSiteEnabled(s),
                },
              ],
            }),
          ]),
        ])
      );
    }
    if (!rows.length) {
      const empty = el("tr", { "data-sites-empty": "1" }, [
        el("td", { colSpan: "10", className: "muted", text: t("无站点", "No sites") }),
      ]);
      tb.appendChild(empty);
    }
    const table = el("table", { className: "sites-dense-table oh-ak-table" }, [thead, tb]);
    bindTableSelection(table, { locale: document.documentElement.lang === "en" ? "en" : "zh" });
    return el("div", { className: "sites-table-wrap table-wrap desktop-only" }, [table]);
  }

  function paintCards() {
    const { page: rows } = pagedSites();
    const list = el("div", { className: "sites-card-list" });
    if (!rows.length) {
      list.appendChild(el("div", { className: "muted", "data-sites-empty": "1", text: t("无站点", "No sites") }));
      return list;
    }
    for (const s of rows) {
      const ps = s.probe_status || "pending";
      list.appendChild(
        el("div", { className: "sites-card" }, [
          el("label", { className: "sites-card-check" }, [
            el("input", {
              type: "checkbox",
              checked: st.selected.has(s.id),
              onChange: (e) => {
                if (e.target.checked) st.selected.add(s.id);
                else st.selected.delete(s.id);
                paintLists();
                paintSticky();
              },
            }),
            el("strong", { text: s.brand || "—" }),
            probeBadge(ps),
          ]),
          el("div", { className: "muted sites-card-url", text: s.base_url || "" }),
          el("div", { className: "sites-card-meta" }, [
            el("span", { text: `${t("区域", "Region")} ${s.region || "—"}` }),
            el("span", { text: s.enabled ? t("已启用", "Enabled") : t("已停用", "Disabled") }),
            el("span", { text: `${t("变体", "Variants")} ${s.variant_count ?? 0}` }),
            el("span", { title: lastCollectHint(s) || null, text: `${t("最近成功", "Last")} ${lastCollectText(s)}` }),
            el("span", {}, [document.createTextNode(`${t("今日", "Today")} `), todayBadge(s.today_collect_status, s)]),
          ]),
          renderRowActions({
            editLabel: t("编辑", "Edit"),
            moreLabel: "⋯",
            deleteLabel: t("删除", "Delete"),
            onEdit: () => openEditSite(s),
            onDelete: () => deleteSite(s),
            items: [
              {
                label: t("探测", "Probe"),
                onClick: async () => {
                  setBusy(true);
                  try {
                    await api(`/api/projects/${projectId}/sites/${s.id}/probe`, { method: "POST" });
                    flash(t("探测完成", "Probe finished"), false);
                    await reloadAfterWrite();
                  } finally {
                    setBusy(false);
                  }
                },
              },
              {
                label: s.enabled ? t("停用", "Disable") : t("启用", "Enable"),
                onClick: () => toggleSiteEnabled(s),
              },
            ],
          }),
        ])
      );
    }
    return list;
  }

  function paintStickyBar() {
    const n = st.selected.size;
    const ids = [...st.selected];
    return el("div", { className: "sites-sticky-bar" }, [
      el("span", { className: "muted", text: t(`已选 ${n}`, `${n} selected`) }),
      el("button", {
        type: "button",
        className: "btn wide",
        text: t("批量探测", "Probe selected"),
        disabled: !n || st.busy,
        onClick: async () => {
          setBusy(true);
          try {
            await api("/api/jobs", {
              method: "POST",
              body: JSON.stringify({ project_id: projectId, data_type: "probe", site_ids: ids }),
            });
            flash(t(`已入队探测 ${n} 站`, `Queued probe for ${n} sites`), false);
          } catch (e) {
            flash(explainError(e));
          } finally {
            setBusy(false);
          }
        },
      }),
      el("button", {
        type: "button",
        className: "btn wide",
        text: t("批量启用", "Enable selected"),
        disabled: !n || st.busy,
        onClick: () => runBatch("enable"),
      }),
      el("button", {
        type: "button",
        className: "btn wide",
        text: t("批量停用", "Disable selected"),
        disabled: !n || st.busy,
        onClick: () => runBatch("disable"),
      }),
      el("button", {
        type: "button",
        className: "btn wide",
        text: t("批量采集", "Collect selected"),
        disabled: !n || st.busy,
        onClick: async () => {
          setBusy(true);
          try {
            await api("/api/jobs", {
              method: "POST",
              body: JSON.stringify({ project_id: projectId, data_type: "price", site_ids: ids }),
            });
            flash(t(`已入队采集 ${n} 站`, `Queued collect for ${n} sites`), false);
          } catch (e) {
            flash(explainError(e));
          } finally {
            setBusy(false);
          }
        },
      }),
      el("button", {
        type: "button",
        className: "btn wide",
        text: t("批量删除", "Delete selected"),
        disabled: !n || st.busy,
        onClick: async () => {
          if (!(await confirmDialog({ message: t(`确认删除选中的 ${n} 个站点及其数据？`, `Delete ${n} selected sites and their data?`) }))) return;
          await runBatch("delete");
        },
      }),
    ]);
  }

  async function runBatch(action) {
    const ids = [...st.selected];
    if (!ids.length) return;
    setBusy(true);
    try {
      const res = await api(`/api/projects/${projectId}/sites/batch-action`, {
        method: "POST",
        body: JSON.stringify({ action, site_ids: ids }),
      });
      const skipped = res.skipped || [];
      const failed = res.failed || [];
      const actionLabel =
        action === "enable" ? t("启用", "Enable") : action === "disable" ? t("停用", "Disable") : t("删除", "Delete");
      let msg = t(
        `${actionLabel}：成功 ${(res.succeeded || []).length}`,
        `${actionLabel}: ${(res.succeeded || []).length} succeeded`
      );
      if (skipped.length) msg += t(` · 跳过 ${skipped.length}`, ` · skipped ${skipped.length}`);
      if (failed.length) msg += t(` · 失败 ${failed.length}`, ` · failed ${failed.length}`);
      flash(msg, failed.length > 0);
      if (skipped.length && action === "enable") {
        flash(t(`启用跳过 ${skipped.length} 站（探测未通过）`, `Skipped enabling ${skipped.length} sites that did not pass probe`), true);
      }
      clearSelection();
      await reloadAfterWrite();
    } catch (e) {
      flash(explainError(e));
    } finally {
      setBusy(false);
    }
  }

  function paintDrawerBody() {
    const isPaste = st.drawer !== "manual";
    const tabs = el("div", { className: "row-actions" }, [
      el("button", {
        type: "button",
        className: "btn wide",
        text: t("批量粘贴", "Paste URLs"),
        "aria-pressed": String(isPaste),
        onClick: () => {
          st.drawer = "paste";
          openPasteDrawer();
        },
      }),
      el("button", {
        type: "button",
        className: "btn wide",
        text: t("手工单站", "Add one"),
        "aria-pressed": String(!isPaste),
        onClick: () => {
          st.drawer = "manual";
          openPasteDrawer();
        },
      }),
    ]);
    let body;
    if (isPaste) {
      const brand = el("input", { id: "wb-paste-brand", placeholder: t("品牌", "Brand"), value: st.brand });
      const ta = el("textarea", {
        id: "wb-paste-urls",
        rows: "10",
        placeholder: t("每行一个 URL", "One URL per line"),
      });
      body = el("div", {}, [
        el("label", { className: "field" }, [el("span", { text: t("品牌", "Brand") }), brand]),
        el("label", { className: "field" }, [el("span", { text: t("URL 列表", "URL list") }), ta]),
        el("button", {
          type: "button",
          className: "btn primary wide",
          text: t("导入", "Import"),
          onClick: async () => {
            const b = brand.value.trim() || "Unknown";
            const urls = ta.value
              .split(/\r?\n/)
              .map((x) => x.trim())
              .filter(Boolean);
            if (!urls.length) {
              flash(t("无 URL", "No URLs"));
              return;
            }
            const sites = urls.map((u) => ({ brand: b, base_url: u, enabled: false }));
            setBusy(true);
            try {
              await api(`/api/projects/${projectId}/sites/batch`, {
                method: "POST",
                body: JSON.stringify({ brand: b, sites }),
              });
              flash(t(`已导入 ${urls.length} 站`, `Imported ${urls.length} sites`), false);
              st.drawer = null;
              closeSideDrawer();
              await reloadAfterWrite();
            } finally {
              setBusy(false);
            }
          },
        }),
      ]);
    } else {
      const brand = el("input", { id: "wb-man-brand", placeholder: t("品牌", "Brand") });
      const url = el("input", { id: "wb-man-url", placeholder: "https://..." });
      const region = el("input", { id: "wb-man-region", placeholder: t("区域 可选", "Region optional") });
      body = el("div", {}, [
        el("label", { className: "field" }, [el("span", { text: t("品牌", "Brand") }), brand]),
        el("label", { className: "field" }, [el("span", { text: "URL" }), url]),
        el("label", { className: "field" }, [el("span", { text: t("区域", "Region") }), region]),
        el("button", {
          type: "button",
          className: "btn primary wide",
          text: t("添加", "Add"),
          onClick: async () => {
            setBusy(true);
            try {
              await api(`/api/projects/${projectId}/sites`, {
                method: "POST",
                body: JSON.stringify({
                  brand: brand.value.trim(),
                  base_url: url.value.trim(),
                  region: region.value.trim() || null,
                  enabled: false,
                }),
              });
              flash(t("已添加", "Added"), false);
              st.drawer = null;
              closeSideDrawer();
              await reloadAfterWrite();
            } finally {
              setBusy(false);
            }
          },
        }),
      ]);
    }
    return el("div", { className: "sites-drawer-body" }, [tabs, body]);
  }

  paintChrome();
  paintLists();
  paintSegCounts();
  const ready = reload();
  return {
    reload: async () => {
      invalidateSites(projectId);
      await reload({ force: true });
    },
    ready,
  };
}
