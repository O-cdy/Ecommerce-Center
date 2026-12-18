import { clear, el } from "../shared/dom.js";

/**
 * Progressive sites workbench: dense table ≥75% viewport;
 * 48px compact discover bar; expand-in-place candidates; paste/manual in drawer.
 */
export function renderSitesWorkbench(panel, { projectId, api, flash, onBusy } = {}) {
  const st = {
    sites: [],
    filter: "all", // all|pass|fail|pending|enabled|disabled
    q: "",
    selected: new Set(),
    discoverOpen: false,
    candidates: [],
    drawer: null, // paste|manual|null
    brand: "",
    root: "",
    busy: false,
  };

  const root = el("div", { className: "sites-workbench" });
  panel.appendChild(root);

  function setBusy(v) {
    st.busy = v;
    if (onBusy) onBusy(v);
  }

  function clearSelection() {
    st.selected.clear();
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
      if (q) {
        const hay = `${s.brand || ""} ${s.base_url || ""} ${s.region || ""} ${s.id || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  async function reload() {
    const data = await api(`/api/projects/${projectId}/sites`);
    st.sites = data.sites || [];
    // drop selections that no longer exist
    const ids = new Set(st.sites.map((s) => s.id));
    for (const id of [...st.selected]) {
      if (!ids.has(id)) st.selected.delete(id);
    }
    paint();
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

  function paint() {
    clear(root);
    const kids = [
      paintQuickBar(),
      st.discoverOpen ? paintDiscoverPanel() : el("div", { hidden: true }),
      paintSegFilters(),
      paintTable(),
      paintCards(),
    ];
    if (st.selected.size > 0) kids.push(paintStickyBar());
    kids.push(st.drawer ? paintDrawer() : el("div", { hidden: true }));
    root.append(...kids);
  }

  function paintQuickBar() {
    const brandIn = el("input", {
      type: "text",
      placeholder: "品牌名",
      value: st.brand,
      "aria-label": "品牌名",
      onInput: (e) => {
        st.brand = e.target.value;
      },
    });
    const rootIn = el("input", {
      type: "text",
      placeholder: "根域名",
      value: st.root,
      "aria-label": "根域名",
      onInput: (e) => {
        st.root = e.target.value;
      },
    });
    const discoverBtn = el("button", {
      type: "button",
      className: "btn primary wide",
      text: "识别旗下站点",
      disabled: st.busy,
      onClick: async () => {
        const brand = st.brand.trim();
        const domain = st.root.trim();
        if (!domain) {
          flash("请填写根域名");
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
          paint();
          flash(`发现 ${st.candidates.length} 个候选`, false);
        } finally {
          setBusy(false);
        }
      },
    });
    const secondary = el("button", {
      type: "button",
      className: "btn wide",
      text: "+ 批量粘贴 / 手工添加",
      onClick: () => {
        st.drawer = "paste";
        paint();
      },
    });
    return el("div", { className: "sites-quickbar" }, [
      brandIn,
      rootIn,
      discoverBtn,
      secondary,
    ]);
  }

  function paintDiscoverPanel() {
    const rows = st.candidates.map((c) => {
      const disabled = !!c.already_in_project;
      const cb = el("input", {
        type: "checkbox",
        disabled,
        checked: !disabled,
        dataset: { url: c.url },
      });
      // dataset via attribute for older path
      cb.dataset.url = c.url;
      cb.dataset.form = c.form || "独立域";
      cb.dataset.region = c.region || "";
      cb.dataset.currency = c.currency || "";
      return el("label", { className: "cand-row" + (disabled ? " muted" : "") }, [
        cb,
        el("span", { text: c.url }),
        el("span", { className: "pill", text: c.form || "—" }),
        disabled ? el("span", { className: "pill", text: "已在项目" }) : null,
      ].filter(Boolean));
    });
    const list = el("div", { className: "cand-list" }, rows.length ? rows : [el("div", { className: "muted", text: "无候选" })]);
    return el("div", { className: "discover-panel card" }, [
      el("div", { className: "discover-head" }, [
        el("strong", { text: "候选站点" }),
        el("button", {
          type: "button",
          className: "btn wide",
          text: "收起",
          onClick: () => {
            st.discoverOpen = false;
            paint();
          },
        }),
      ]),
      list,
      el("div", { className: "row-actions" }, [
        el("button", {
          type: "button",
          className: "btn primary wide",
          text: "批量加入",
          disabled: st.busy,
          onClick: () => addSelectedCandidates(false),
        }),
        el("button", {
          type: "button",
          className: "btn wide",
          text: "加入并后台探测",
          disabled: st.busy,
          onClick: () => addSelectedCandidates(true),
        }),
      ]),
    ]);
  }

  async function addSelectedCandidates(andProbe) {
    const boxes = root.querySelectorAll(".cand-list input[type=checkbox]:checked:not(:disabled)");
    const sites = [...boxes].map((b) => ({
      brand: st.brand.trim() || "Unknown",
      base_url: b.dataset.url,
      region: b.dataset.region || null,
      form: b.dataset.form || "独立域",
      currency: b.dataset.currency || null,
      enabled: false,
    }));
    if (!sites.length) {
      flash("未勾选新候选");
      return;
    }
    setBusy(true);
    try {
      const res = await api(`/api/projects/${projectId}/sites/batch`, {
        method: "POST",
        body: JSON.stringify({ brand: st.brand.trim() || "Unknown", sites }),
      });
      const ids = (res.sites || []).map((s) => s.id).filter(Boolean);
      flash(`已加入 ${ids.length} 站`, false);
      if (andProbe && ids.length) {
        await api("/api/jobs", {
          method: "POST",
          body: JSON.stringify({ project_id: projectId, data_type: "probe", site_ids: ids }),
        });
        flash(`已加入 ${ids.length} 站并入队探测`, false);
      }
      await reload();
    } finally {
      setBusy(false);
    }
  }

  function paintSegFilters() {
    const counts = segCounts();
    const segs = [
      ["all", "全部"],
      ["pass", "pass"],
      ["fail", "fail"],
      ["pending", "pending"],
      ["enabled", "已启用"],
      ["disabled", "已停用"],
    ];
    const search = el("input", {
      type: "search",
      id: "sites-table-search",
      className: "sites-table-search",
      placeholder: "搜索品牌 / 域名 / 国家",
      value: st.q || "",
      "aria-label": "搜索站点表",
      onInput: (e) => {
        st.q = e.target.value || "";
        paint();
      },
    });
    return el("div", { className: "sites-seg-row" }, [
      search,
      el(
        "div",
        { className: "sites-seg chrome-seg" },
        segs.map(([v, t]) =>
          el("button", {
            type: "button",
            className: "btn wide",
            text: `${t} (${counts[v] ?? 0})`,
            "aria-pressed": String(st.filter === v),
            onClick: () => {
              st.filter = v;
              clearSelection();
              paint();
            },
          })
        )
      ),
    ]);
  }

  function paintTable() {
    const rows = filteredSites();
    const thead = el("thead", {}, [
      el("tr", {}, [
        el("th", {}, [
          el("input", {
            type: "checkbox",
            title: "全选当前筛选",
            checked: rows.length > 0 && rows.every((s) => st.selected.has(s.id)),
            onChange: (e) => {
              if (e.target.checked) rows.forEach((s) => st.selected.add(s.id));
              else rows.forEach((s) => st.selected.delete(s.id));
              paint();
            },
          }),
        ]),
        ...["品牌", "区域", "URL", "探测", "启用", "变体", "操作"].map((t) => el("th", { text: t })),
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
                paint();
              },
            }),
          ]),
          el("td", { text: s.brand || "—" }),
          el("td", { text: s.region || "—" }),
          el("td", { className: "url-cell", text: s.base_url }),
          el("td", {}, [el("span", { className: "pill" + (ps === "pass" ? " ok" : ps === "fail" ? " bad" : ""), text: ps })]),
          el("td", { text: s.enabled ? "是" : "否" }),
          el("td", { text: String(s.variant_count ?? 0) }),
          el("td", { className: "row-actions tight" }, [
            el("button", {
              type: "button",
              className: "btn wide",
              text: "探测",
              onClick: async () => {
                setBusy(true);
                try {
                  await api(`/api/projects/${projectId}/sites/${s.id}/probe`, { method: "POST" });
                  flash("探测完成", false);
                  await reload();
                } finally {
                  setBusy(false);
                }
              },
            }),
            el("button", {
              type: "button",
              className: "btn wide",
              text: s.enabled ? "停用" : "启用",
              onClick: async () => {
                if (!s.enabled && ps !== "pass") {
                  flash("仅 pass 可启用");
                  return;
                }
                await api(`/api/projects/${projectId}/sites/${s.id}`, {
                  method: "PATCH",
                  body: JSON.stringify({ enabled: !s.enabled }),
                });
                await reload();
              },
            }),
          ]),
        ])
      );
    }
    if (!rows.length) {
      tb.appendChild(el("tr", {}, [el("td", { colSpan: "8", className: "muted", text: "无站点" })]));
    }
    return el("div", { className: "sites-table-wrap table-wrap desktop-only" }, [
      el("table", { className: "sites-dense-table" }, [thead, tb]),
    ]);
  }

  function paintCards() {
    const rows = filteredSites();
    const list = el("div", { className: "sites-card-list" });
    if (!rows.length) {
      list.appendChild(el("div", { className: "muted", text: "无站点" }));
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
                paint();
              },
            }),
            el("strong", { text: s.brand || "—" }),
            el("span", { className: "pill" + (ps === "pass" ? " ok" : ps === "fail" ? " bad" : ""), text: ps }),
          ]),
          el("div", { className: "muted", text: s.base_url || "" }),
          el("div", { className: "sites-card-meta" }, [
            el("span", { text: `区域 ${s.region || "—"}` }),
            el("span", { text: s.enabled ? "已启用" : "已停用" }),
            el("span", { text: `变体 ${s.variant_count ?? 0}` }),
          ]),
          el("div", { className: "row-actions" }, [
            el("button", {
              type: "button",
              className: "btn wide",
              text: "探测",
              onClick: async () => {
                setBusy(true);
                try {
                  await api(`/api/projects/${projectId}/sites/${s.id}/probe`, { method: "POST" });
                  flash("探测完成", false);
                  await reload();
                } finally {
                  setBusy(false);
                }
              },
            }),
            el("button", {
              type: "button",
              className: "btn wide",
              text: s.enabled ? "停用" : "启用",
              onClick: async () => {
                if (!s.enabled && ps !== "pass") {
                  flash("仅 pass 可启用");
                  return;
                }
                await api(`/api/projects/${projectId}/sites/${s.id}`, {
                  method: "PATCH",
                  body: JSON.stringify({ enabled: !s.enabled }),
                });
                await reload();
              },
            }),
          ]),
        ])
      );
    }
    return list;
  }

  function paintStickyBar() {
    const n = st.selected.size;
    const ids = [...st.selected];
    return el("div", { className: "sites-sticky-bar" }, [
      el("span", { className: "muted", text: `已选 ${n}` }),
      el("button", {
        type: "button",
        className: "btn wide",
        text: "批量探测",
        disabled: !n || st.busy,
        onClick: async () => {
          setBusy(true);
          try {
            await api("/api/jobs", {
              method: "POST",
              body: JSON.stringify({ project_id: projectId, data_type: "probe", site_ids: ids }),
            });
            flash(`已入队探测 ${n} 站`, false);
          } finally {
            setBusy(false);
          }
        },
      }),
      el("button", {
        type: "button",
        className: "btn wide",
        text: "批量启用",
        disabled: !n || st.busy,
        onClick: () => runBatch("enable"),
      }),
      el("button", {
        type: "button",
        className: "btn wide",
        text: "批量停用",
        disabled: !n || st.busy,
        onClick: () => runBatch("disable"),
      }),
      el("button", {
        type: "button",
        className: "btn wide",
        text: "批量采集",
        disabled: !n || st.busy,
        onClick: async () => {
          setBusy(true);
          try {
            await api("/api/jobs", {
              method: "POST",
              body: JSON.stringify({ project_id: projectId, data_type: "price", site_ids: ids }),
            });
            flash(`已入队采集 ${n} 站`, false);
          } finally {
            setBusy(false);
          }
        },
      }),
      el("button", {
        type: "button",
        className: "btn wide",
        text: "批量删除",
        disabled: !n || st.busy,
        onClick: async () => {
          if (!confirm(`确认删除选中的 ${n} 个站点及其数据？`)) return;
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
      let msg = `${action}: 成功 ${(res.succeeded || []).length}`;
      if (skipped.length) msg += ` · 跳过 ${skipped.length}`;
      if (failed.length) msg += ` · 失败 ${failed.length}`;
      flash(msg, failed.length > 0);
      if (skipped.length && action === "enable") {
        flash(`启用跳过 ${skipped.length} 站（非 pass）`, true);
      }
      clearSelection();
      await reload();
    } finally {
      setBusy(false);
    }
  }

  function paintDrawer() {
    const isPaste = st.drawer === "paste";
    const overlay = el("div", {
      className: "drawer-overlay",
      onClick: (e) => {
        if (e.target === overlay) {
          st.drawer = null;
          paint();
        }
      },
    });
    const tabs = el("div", { className: "row-actions" }, [
      el("button", {
        type: "button",
        className: "btn wide",
        text: "批量粘贴",
        "aria-pressed": String(isPaste),
        onClick: () => {
          st.drawer = "paste";
          paint();
        },
      }),
      el("button", {
        type: "button",
        className: "btn wide",
        text: "手工单站",
        "aria-pressed": String(!isPaste),
        onClick: () => {
          st.drawer = "manual";
          paint();
        },
      }),
      el("button", {
        type: "button",
        className: "btn wide",
        text: "关闭",
        onClick: () => {
          st.drawer = null;
          paint();
        },
      }),
    ]);
    let body;
    if (isPaste) {
      const brand = el("input", { id: "wb-paste-brand", placeholder: "品牌", value: st.brand });
      const ta = el("textarea", {
        id: "wb-paste-urls",
        rows: "10",
        placeholder: "每行一个 URL",
      });
      body = el("div", {}, [
        el("label", { className: "field" }, [el("span", { text: "品牌" }), brand]),
        el("label", { className: "field" }, [el("span", { text: "URL 列表" }), ta]),
        el("button", {
          type: "button",
          className: "btn primary wide",
          text: "导入",
          onClick: async () => {
            const b = brand.value.trim() || "Unknown";
            const urls = ta.value
              .split(/\r?\n/)
              .map((x) => x.trim())
              .filter(Boolean);
            if (!urls.length) {
              flash("无 URL");
              return;
            }
            const sites = urls.map((u) => ({ brand: b, base_url: u, enabled: false }));
            setBusy(true);
            try {
              await api(`/api/projects/${projectId}/sites/batch`, {
                method: "POST",
                body: JSON.stringify({ brand: b, sites }),
              });
              flash(`已导入 ${urls.length} 站`, false);
              st.drawer = null;
              await reload();
            } finally {
              setBusy(false);
            }
          },
        }),
      ]);
    } else {
      const brand = el("input", { id: "wb-man-brand", placeholder: "品牌" });
      const url = el("input", { id: "wb-man-url", placeholder: "https://..." });
      const region = el("input", { id: "wb-man-region", placeholder: "区域 可选" });
      body = el("div", {}, [
        el("label", { className: "field" }, [el("span", { text: "品牌" }), brand]),
        el("label", { className: "field" }, [el("span", { text: "URL" }), url]),
        el("label", { className: "field" }, [el("span", { text: "区域" }), region]),
        el("button", {
          type: "button",
          className: "btn primary wide",
          text: "添加",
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
              flash("已添加", false);
              st.drawer = null;
              await reload();
            } finally {
              setBusy(false);
            }
          },
        }),
      ]);
    }
    const panelEl = el("aside", { className: "sites-drawer" }, [
      el("strong", { text: "添加站点" }),
      tabs,
      body,
    ]);
    overlay.appendChild(panelEl);
    return overlay;
  }

  reload().catch((e) => flash(e.message || String(e)));
  return { reload };
}
