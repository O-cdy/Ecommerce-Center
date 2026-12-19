/**
 * Same-page shell: oh-topbar + Board/Admin (no iframe).
 */
import { apiFetch } from "/web/shared/api.js";
import { applyLocale, mountOhTopbar } from "/web/vendor/oh/topbar.js";
import { mountBoard } from "/web/board/board.js";
import { mountAdmin } from "/web/admin/admin.js";

// Product UI copy is Chinese-first. Clear stale en + legacy keys so view seg is 看板/管理
// even on first open or after old cached platform-locale / news-board-ui-lang=en.
try {
  localStorage.removeItem("news-board-ui-lang");
  applyLocale("zh", { notify: false });
} catch {
  try {
    localStorage.setItem("platform-locale", "zh");
  } catch {
    /* ignore */
  }
}

const DESKTOP_MIN = 1024;

function readView() {
  const sp = new URLSearchParams(location.search);
  return sp.get("view") === "admin" ? "admin" : "board";
}

function writeView(view, projectId) {
  const sp = new URLSearchParams(location.search);
  if (view === "admin") sp.set("view", "admin");
  else sp.delete("view");
  if (projectId) sp.set("project_id", projectId);
  const qs = sp.toString();
  history.replaceState(null, "", qs ? `?${qs}` : location.pathname);
}

function applyLayout() {
  const layout = window.innerWidth >= DESKTOP_MIN ? "viewport-fit" : "scroll";
  document.body.dataset.layout = layout;
  return layout;
}

async function boot() {
  applyLayout();
  window.addEventListener("resize", applyLayout);

  const health = await apiFetch("health", "/api/health");
  const projects = await apiFetch("projects", "/api/projects");
  const list = projects.projects || [];
  const sp = new URLSearchParams(location.search);
  let projectId =
    sp.get("project_id") || localStorage.getItem("si_project_id") || (list[0] && list[0].id) || "";
  if (projectId) localStorage.setItem("si_project_id", projectId);

  const projectSelectWrap = document.createElement("label");
  projectSelectWrap.className = "oh-topbar__pill";
  projectSelectWrap.innerHTML = `<span>项目</span>`;
  const sel = document.createElement("select");
  sel.id = "project-select";
  for (const p of list) {
    const opt = document.createElement("option");
    opt.value = p.id;
    opt.textContent = p.name;
    if (p.id === projectId) opt.selected = true;
    sel.appendChild(opt);
  }
  projectSelectWrap.appendChild(sel);

  const displaySeg = document.createElement("div");
  displaySeg.className = "oh-topbar__seg";
  displaySeg.id = "display-seg";
  displaySeg.innerHTML = `
    <button type="button" data-display="native" aria-pressed="true">原币</button>
    <button type="button" data-display="base" aria-pressed="false">USD</button>
  `;

  const fxBadge = document.createElement("span");
  fxBadge.className = "oh-topbar__fx";
  fxBadge.id = "fx-meta";
  fxBadge.textContent = "FX —";

  let view = readView();
  let boardApi = null;
  let adminApi = null;
  let topbarApi = null;
  const viewRoot = document.getElementById("view-root");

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
      adminApi = await mountAdmin(viewRoot, {
        projectId,
        host: "shell",
        onProjectChange: (id, created) => {
          projectId = id;
          if (created && created.id && ![...sel.options].some((o) => o.value === created.id)) {
            const opt = document.createElement("option");
            opt.value = created.id;
            opt.textContent = created.name || created.id;
            sel.appendChild(opt);
          }
          sel.value = id;
          localStorage.setItem("si_project_id", id);
          writeView(view, projectId);
        },
      });
    } else {
      boardApi = await mountBoard(viewRoot, {
        projectId,
        host: "shell",
        display: displaySeg.querySelector('[aria-pressed="true"]')?.dataset.display || "native",
        onFxMeta: (text, meta) => {
          topbarApi && topbarApi.setFxText(text || "汇率 —", meta);
        },
        onProjectChange: (id) => {
          projectId = id;
          sel.value = id;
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

  sel.onchange = () => {
    projectId = sel.value;
    localStorage.setItem("si_project_id", projectId);
    show(view);
  };

  topbarApi = mountOhTopbar(document.getElementById("oh-topbar-root"), {
    brandText: health.display_name || "Ecommerce Center",
    mode: "standalone",
    view,
    projectSelect: projectSelectWrap,
    fxBadge,
    displaySeg,
    exportHref: projectId
      ? `/web/board/?project_id=${encodeURIComponent(projectId)}&host=export`
      : "/web/board/?host=export",
    onViewChange: (v) => show(v),
    onRefresh: () => {
      if (view === "admin" && adminApi && adminApi.refresh) adminApi.refresh();
      else if (boardApi && boardApi.refresh) boardApi.refresh();
    },
    onLocaleChange: () => show(view),
  });

  document.title = health.display_name || "Ecommerce Center";
  await show(view);
}

boot().catch((e) => {
  document.getElementById("view-root").textContent = String(e);
});
