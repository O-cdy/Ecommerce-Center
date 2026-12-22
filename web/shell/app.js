/**
 * Same-page shell: oh-topbar + Board/Admin (no iframe).
 */
import { mountOhTopbar, readLocale } from "/web/vendor/oh/topbar.js";
import { renderStateBanner } from "/web/shared/components/state-banner.js";
import { fetchJsonTimeout } from "/web/shared/boot-fetch.js";
import {
  compactFxText,
  formatUpdatedAt,
  projectRows,
  shopSubtitle,
} from "/web/shared/topbar-time.js";

window.__ohBootReady = true;

let t = (zh) => zh;
let shopHealth = null;
let shopChangelog = [];
function shopDisplayName(health = shopHealth) {
  const locale = readLocale();
  const names = health && health.names ? health.names : {};
  return names[locale] || (health && health.display_name) || "Ecommerce Center";
}
function shopChangelogOpts() {
  return {
    entries: shopChangelog,
    seenKey: "oh-changelog-seen:shop-intel",
    version: (shopChangelog[0] && (shopChangelog[0].version || shopChangelog[0].date)) || "",
  };
}
let explainError = (err) => String((err && err.message) || err || "加载失败");

async function loadI18n() {
  try {
    const mod = await import("/web/admin/admin-i18n.js");
    t = mod.t;
    explainError = mod.explainError;
  } catch {
    /* Board boot must survive admin module failures. */
  }
}

try {
  const locale = readLocale();
  document.documentElement.lang = locale === "en" ? "en" : "zh-CN";
} catch {
  document.documentElement.lang = "zh-CN";
}

const DESKTOP_MIN = 1024;

function readView() {
  const sp = new URLSearchParams(location.search);
  return sp.get("view") === "admin" ? "admin" : "board";
}

function writeView(view, projectId) {
  const sp = new URLSearchParams(location.search);
  if (view === "admin") sp.set("view", "admin");
  else {
    sp.delete("view");
    sp.delete("tab");
    sp.delete("site_q");
    sp.delete("site_filter");
    sp.delete("site_brand");
  }
  if (projectId) sp.set("project_id", projectId);
  const qs = sp.toString();
  history.replaceState(null, "", qs ? `?${qs}` : location.pathname);
}

function applyLayout() {
  const layout = window.innerWidth >= DESKTOP_MIN ? "viewport-fit" : "scroll";
  document.body.dataset.layout = layout;
  return layout;
}

let layoutBound = false;
let boardApi = null;
let adminApi = null;
let topbarApi = null;
let displaySegRef = null;

function showBootState(status, message, onRetry) {
  const viewRoot = document.getElementById("view-root");
  viewRoot.innerHTML = "";
  const host = document.createElement("div");
  host.className = "admin-boot-error state-banner-host";
  viewRoot.appendChild(host);
  renderStateBanner(host, {
    status,
    message,
    onRetry,
    retryLabel: t("重试", "Retry"),
  });
}

function applyShellLocale() {
  if (displaySegRef) {
    const nativeBtn = displaySegRef.querySelector('[data-display="native"]');
    if (nativeBtn) nativeBtn.textContent = t("原币", "Native");
  }
  if (topbarApi && topbarApi.applyLabels) topbarApi.applyLabels();
  if (topbarApi && topbarApi.setSubtitle) topbarApi.setSubtitle(shopSubtitle(readLocale()));
  const brand = document.querySelector(".oh-topbar__brand");
  if (brand) brand.textContent = shopDisplayName();
  document.title = shopDisplayName();
  if (adminApi && adminApi.applyLocale) adminApi.applyLocale();
  else if (boardApi && boardApi.refresh) boardApi.refresh();
}

function syncUpdatedAt(iso) {
  if (!topbarApi || !topbarApi.setUpdatedAt) return;
  const label = formatUpdatedAt(iso, readLocale());
  topbarApi.setUpdatedAt(label.text, label.title);
}

async function reloadProjectList(preferredId) {
  const data = await fetchJsonTimeout("/api/projects");
  const rows = projectRows(data.projects || []);
  const nextId = preferredId || (rows[0] && rows[0].id) || "";
  if (topbarApi && topbarApi.setProjects) {
    topbarApi = topbarApi.setProjects(rows, nextId);
  }
  return { rows, nextId };
}

async function boot() {
  await loadI18n();
  if (!layoutBound) {
    applyLayout();
    window.addEventListener("resize", applyLayout);
    layoutBound = true;
  }

  const viewRoot = document.getElementById("view-root");
  const topbarRoot = document.getElementById("oh-topbar-root");
  let view = readView();

  const embeddedInPlatform = window.parent !== window;
  topbarApi = mountOhTopbar(topbarRoot, {
    brandText: shopDisplayName(),
    mode: "standalone",
    openAs: "shell",
    view,
    showViewSeg: !embeddedInPlatform,
    changelog: shopChangelogOpts(),
    navigateAdmin: false,
    onViewChange: () => {},
    onRefresh: () => boot(),
    onLocaleChange: () => applyShellLocale(),
  });
  showBootState("loading", t("加载中…", "Loading…"));

  let health;
  let list;
  try {
    health = await fetchJsonTimeout("/api/health");
    shopHealth = health;
    try {
      shopChangelog = (await fetchJsonTimeout("/web/changelog.json")).entries || [];
    } catch {
      shopChangelog = [];
    }
    const projects = await fetchJsonTimeout("/api/projects");
    list = projects.projects || [];
  } catch (e) {
    showBootState("error", explainError(e), () => boot());
    return;
  }

  const sp = new URLSearchParams(location.search);
  let projectId =
    sp.get("project_id") || localStorage.getItem("si_project_id") || (list[0] && list[0].id) || "";
  if (projectId) localStorage.setItem("si_project_id", projectId);
  let projectList = projectRows(list);

  const displaySeg = document.createElement("div");
  displaySeg.className = "oh-topbar__seg";
  displaySeg.id = "display-seg";
  displaySeg.innerHTML = `
    <button type="button" data-display="native" aria-pressed="true">${t("原币", "Native")}</button>
    <button type="button" data-display="base" aria-pressed="false">USD</button>
  `;
  displaySegRef = displaySeg;

  const fxBadge = document.createElement("span");
  fxBadge.className = "oh-topbar__fx";
  fxBadge.id = "fx-meta";
  fxBadge.textContent = compactFxText("USD", readLocale());

  async function show(next) {
    view = next;
    writeView(view, projectId);
    topbarApi && topbarApi.setView(view);
    topbarApi && topbarApi.setBoardChromeVisible(view === "board");
    viewRoot.innerHTML = "";
    if (boardApi && boardApi.destroy) boardApi.destroy();
    if (adminApi && adminApi.destroy) adminApi.destroy();
    boardApi = null;
    adminApi = null;
    if (view === "admin") {
      const { mountAdmin } = await import("/web/admin/admin.js");
      adminApi = await mountAdmin(viewRoot, {
        projectId,
        host: "shell",
        onProjectChange: (id, created) => {
          projectId = id;
          const finish = () => {
            localStorage.setItem("si_project_id", id);
            writeView(view, projectId);
          };
          if (created && created.refreshProjects) {
            reloadProjectList(id)
              .then((result) => {
                projectList = result.rows;
                projectId = result.nextId || id;
                finish();
              })
              .catch(() => finish());
            return;
          }
          if (created && created.id && !projectList.some((row) => row.id === created.id)) {
            projectList = [...projectList, { id: created.id, name: created.name || created.id }];
            if (topbarApi && topbarApi.setProjects) topbarApi = topbarApi.setProjects(projectList, id);
          } else if (topbarApi && topbarApi.setProjects) {
            topbarApi = topbarApi.setProjects(projectList, id);
          }
          finish();
        },
      });
    } else {
      const { mountBoard } = await import("/web/board/board.js");
      boardApi = await mountBoard(viewRoot, {
        projectId,
        host: "shell",
        display: displaySeg.querySelector('[aria-pressed="true"]')?.dataset.display || "native",
        onFxMeta: (text, meta) => {
          topbarApi && topbarApi.setFxText(text || compactFxText("USD", readLocale()), meta);
        },
        onUpdatedAt: (iso) => syncUpdatedAt(iso),
        onProjectChange: (id) => {
          projectId = id;
          localStorage.setItem("si_project_id", id);
          writeView(view, projectId);
        },
      });
    }
  }

  displaySeg.querySelectorAll("button").forEach((btn) => {
    btn.onclick = () => {
      displaySeg.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", "false"));
      btn.setAttribute("aria-pressed", "true");
      if (boardApi && boardApi.setDisplay) boardApi.setDisplay(btn.dataset.display);
    };
  });

  topbarApi = mountOhTopbar(topbarRoot, {
    brandText: shopDisplayName(health),
    subtitle: shopSubtitle(readLocale()),
    mode: "standalone",
    openAs: "shell",
    view,
    showViewSeg: window.parent === window,
    changelog: shopChangelogOpts(),
    projects: projectList,
    projectId,
    updatedAt: null,
    fxBadge,
    displaySeg,
    exportHref: projectId
      ? `/web/board/?project_id=${encodeURIComponent(projectId)}&host=export`
      : "/web/board/?host=export",
    navigateAdmin: false,
    onViewChange: (v) => show(v),
    onProjectChange: (id) => {
      projectId = id;
      localStorage.setItem("si_project_id", projectId);
      show(view);
    },
    onRefresh: () => {
      if (view === "admin" && adminApi && adminApi.refresh) adminApi.refresh();
      else if (boardApi && boardApi.refresh) boardApi.refresh();
    },
    onLocaleChange: () => applyShellLocale(),
  });

  document.title = shopDisplayName(health);
  await show(view);
}

boot().catch((e) => {
  try {
    mountOhTopbar(document.getElementById("oh-topbar-root"), {
      brandText: shopDisplayName(),
      mode: "standalone",
      openAs: "shell",
      view: readView(),
      showViewSeg: window.parent === window,
      navigateAdmin: false,
    });
  } catch {
    /* ignore */
  }
  showBootState("error", explainError(e), () => boot());
});
